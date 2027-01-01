"""A1：提交必须绑定 read-tree 时的基准提交（base）。

复现路径：wf 在 read-tree 固定候选树之后、git commit 之前，另一会话用普通 Git 提交
无关路径。旧实现让 git commit 以启动时的当前 HEAD 为父，候选树缺少对方刚提交的内容，
提交后把无关路径反向改写（看似删除）。修复后提交绑定 base 为父，分支引用用 CAS 更新；
base 前移时丢弃候选、重新读取 HEAD 并按原授权核对，最终提交不反向改写该路径，且真实
索引与用户独立暂存不被破坏。
"""

import os
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import tasks  # noqa: E402


def git(root, *args):
    return subprocess.run(["git", *args], cwd=root, capture_output=True, text=True,
                          check=False)


class CommitParentBindingTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="wf-parent-binding-")
        self.root = Path(self._tmp.name) / "repo"
        self.root.mkdir()
        git(self.root, "init", "-q")
        git(self.root, "config", "user.email", "wf-test@example.invalid")
        git(self.root, "config", "user.name", "wf-test")
        (self.root / "a.txt").write_text("base a\n", encoding="utf-8")
        (self.root / "other.txt").write_text("base other\n", encoding="utf-8")
        (self.root / "user-staged.txt").write_text("base staged\n", encoding="utf-8")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm", "base")
        self.base = git(self.root, "rev-parse", "HEAD").stdout.strip()

    def tearDown(self):
        self._tmp.cleanup()

    def _git_env(self):
        return {key: value for key, value in os.environ.items()
                if not key.startswith("GIT_")}

    def test_concurrent_commit_after_read_tree_is_not_reverted(self):
        # 用户独立暂存：提交完成后必须原样保留。
        (self.root / "user-staged.txt").write_text("independent staged change\n",
                                                   encoding="utf-8")
        git(self.root, "add", "--", "user-staged.txt")
        (self.root / "a.txt").write_text("wf change\n", encoding="utf-8")

        real_git = shutil.which("git")
        self.assertTrue(real_git, "git executable not found")
        marker = self.root / ".git" / "concurrent-triggered"
        shim_dir = Path(self._tmp.name) / "shim"
        shim_dir.mkdir()
        shim = shim_dir / "git"
        root_q = str(self.root).replace("'", "'\\''")
        real_q = real_git.replace("'", "'\\''")
        marker_q = str(marker).replace("'", "'\\''")
        shim.write_text(
            "#!/bin/sh\n"
            "case \" $* \" in\n"
            "  *\" read-tree \"*)\n"
            f"    '{real_q}' \"$@\"\n"
            "    rc=$?\n"
            f"    if [ ! -f '{marker_q}' ]; then\n"
            f"      touch '{marker_q}'\n"
            f"      printf 'concurrent other\\n' > '{root_q}/other.txt'\n"
            "      env -u GIT_DIR -u GIT_WORK_TREE -u GIT_INDEX_FILE "
            "-u GIT_OBJECT_DIRECTORY -u GIT_COMMON_DIR "
            f"'{real_q}' -C '{root_q}' add -- other.txt\n"
            "      env -u GIT_DIR -u GIT_WORK_TREE -u GIT_INDEX_FILE "
            "-u GIT_OBJECT_DIRECTORY -u GIT_COMMON_DIR "
            f"'{real_q}' -C '{root_q}' commit -qm 'concurrent: unrelated other.txt' "
            "-- other.txt\n"
            "    fi\n"
            "    exit $rc\n"
            "    ;;\n"
            "  *)\n"
            f"    exec '{real_q}' \"$@\"\n"
            "    ;;\n"
            "esac\n",
            encoding="utf-8")
        shim.chmod(shim.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)

        expected = tasks.delivery_blob_ids(str(self.root), ["a.txt"])
        env = self._git_env()
        env["PATH"] = str(shim_dir) + os.pathsep + env.get("PATH", "")
        with mock.patch.dict(os.environ, env, clear=True):
            result = tasks._commit_paths(
                str(self.root), ["a.txt"], "wf: t1", expected_ids=expected)

        self.assertTrue(result.get("committed"), result)
        self.assertTrue(marker.exists(), "并发提交未在 read-tree 后触发")
        # 并发提交的无关路径必须保留在 HEAD，且 wf 提交只含自己的路径（没有反向改写）。
        self.assertEqual(git(self.root, "show", "HEAD:other.txt").stdout,
                         "concurrent other\n")
        self.assertEqual(git(self.root, "show", "HEAD:a.txt").stdout, "wf change\n")
        self.assertEqual(
            git(self.root, "show", "--no-renames", "--name-only", "--format=", "HEAD"
                ).stdout.splitlines(),
            ["a.txt"])
        parents = git(self.root, "rev-list", "--parents", "-n", "1", "HEAD").stdout.split()
        self.assertEqual(len(parents), 2)
        self.assertEqual(git(self.root, "show", f"{parents[1]}:other.txt").stdout,
                         "concurrent other\n",
                         "wf 提交必须接在并发提交之后，而不是把旧候选树接到新父提交上")
        # 真实索引：用户独立暂存保留，本次提交路径已同步到新 HEAD（不留下反向暂存）。
        self.assertEqual(git(self.root, "show", ":user-staged.txt").stdout,
                         "independent staged change\n")
        self.assertEqual(git(self.root, "diff", "--cached", "--name-only").stdout.splitlines(),
                         ["user-staged.txt"])
        self.assertFalse((self.root / ".git" / "index.lock").exists())

    def test_concurrent_commit_during_commit_causes_cas_conflict_and_retry(self):
        """pre-commit 期间另一进程提交无关路径：CAS 失败丢弃候选并重试，不反向改写。"""
        (self.root / "user-staged.txt").write_text("independent staged change\n",
                                                   encoding="utf-8")
        git(self.root, "add", "--", "user-staged.txt")
        (self.root / "a.txt").write_text("wf change during commit\n", encoding="utf-8")
        marker = self.root / ".git" / "precommit-concurrent"
        hook = self.root / ".git" / "hooks" / "pre-commit"
        hook.write_text(
            "#!/bin/sh\n"
            f"if [ ! -f '{marker}' ]; then\n"
            f"  touch '{marker}'\n"
            f"  printf 'concurrent other\\n' > '{self.root}/other.txt'\n"
            "  env -u GIT_DIR -u GIT_WORK_TREE -u GIT_INDEX_FILE "
            "-u GIT_OBJECT_DIRECTORY -u GIT_COMMON_DIR -u GIT_PREFIX "
            f"git -C '{self.root}' add -- other.txt\n"
            "  env -u GIT_DIR -u GIT_WORK_TREE -u GIT_INDEX_FILE "
            "-u GIT_OBJECT_DIRECTORY -u GIT_COMMON_DIR -u GIT_PREFIX "
            f"git -C '{self.root}' commit -qm 'concurrent during pre-commit' -- other.txt\n"
            "fi\n"
            "exit 0\n",
            encoding="utf-8")
        hook.chmod(hook.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
        expected = tasks.delivery_blob_ids(str(self.root), ["a.txt"])
        result = tasks._commit_paths(
            str(self.root), ["a.txt"], "wf: t1", expected_ids=expected)
        self.assertTrue(result.get("committed"), result)
        self.assertTrue(marker.exists(), "pre-commit 并发提交未触发")
        self.assertEqual(git(self.root, "show", "HEAD:other.txt").stdout,
                         "concurrent other\n")
        self.assertEqual(
            git(self.root, "show", "--no-renames", "--name-only", "--format=", "HEAD"
                ).stdout.splitlines(),
            ["a.txt"])
        self.assertEqual(git(self.root, "show", ":user-staged.txt").stdout,
                         "independent staged change\n")
        self.assertEqual(git(self.root, "diff", "--cached", "--name-only").stdout.splitlines(),
                         ["user-staged.txt"])

    def _write_fake_gpg(self, exit_code=0):
        script = self.root / "fake-gpg"
        if exit_code:
            script.write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")
        else:
            script.write_text(
                "#!/bin/sh\n"
                "cat >/dev/null\n"
                "cat <<'SIG'\n"
                "-----BEGIN PGP SIGNATURE-----\n"
                "\n"
                "ZmFrZS1zaWduYXR1cmU=\n"
                "-----END PGP SIGNATURE-----\n"
                "SIG\n"
                "printf '[GNUPG:] SIG_CREATED D 1 1 00 0 0 0\\n' >&2\n"
                "exit 0\n",
                encoding="utf-8")
        script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
        return script

    def _configure_include_signing(self, gpg_program):
        include = self.root / ".git" / "signing.inc"
        include.write_text(
            "[commit]\n"
            "\tgpgSign = true\n"
            "[gpg]\n"
            f"\tprogram = {gpg_program}\n"
            "[user]\n"
            "\tsigningkey = test-key\n",
            encoding="utf-8")
        # 相对 include.path：相对 .git/config 所在目录解析。
        git(self.root, "config", "include.path", "signing.inc")

    def test_relative_include_signing_failure_keeps_head(self):
        self._configure_include_signing(self._write_fake_gpg(exit_code=1))
        (self.root / "a.txt").write_text("signed change\n", encoding="utf-8")
        before = git(self.root, "rev-parse", "HEAD").stdout.strip()
        with self.assertRaises(tasks.TaskError) as caught:
            tasks._commit_paths(str(self.root), ["a.txt"], "wf: signed failure")
        self.assertEqual(caught.exception.code, "WF_PERSISTENCE_FAILED")
        self.assertEqual(git(self.root, "rev-parse", "HEAD").stdout.strip(), before)

    def test_relative_include_signing_success_embeds_signature(self):
        self._configure_include_signing(self._write_fake_gpg(exit_code=0))
        (self.root / "a.txt").write_text("signed change\n", encoding="utf-8")
        result = tasks._commit_paths(str(self.root), ["a.txt"], "wf: signed success")
        self.assertTrue(result.get("committed"), result)
        commit = git(self.root, "cat-file", "commit", "HEAD").stdout
        self.assertIn("gpgsig", commit)
        self.assertIn("ZmFrZS1zaWduYXR1cmU=", commit)
        self.assertEqual(git(self.root, "show", "HEAD:a.txt").stdout, "signed change\n")

    def test_includeif_gitdir_signing_failure_keeps_head(self):
        """includeIf gitdir 在真实仓库匹配时，临时提交上下文也必须沿用该签名配置。"""
        self._write_fake_gpg(exit_code=1)
        signing = self.root / ".git" / "signing.inc"
        signing.write_text(
            "[commit]\n\tgpgSign = true\n"
            f"[gpg]\n\tprogram = {self.root / 'fake-gpg'}\n"
            "[user]\n\tsigningKey = test-key\n", encoding="utf-8")
        gitdir = os.path.realpath(self.root / ".git")
        with open(self.root / ".git" / "config", "a", encoding="utf-8") as handle:
            handle.write(f'[includeIf "gitdir:{gitdir}"]\n\tpath = signing.inc\n')
        (self.root / "a.txt").write_text("conditional signed change\n", encoding="utf-8")
        before = git(self.root, "rev-parse", "HEAD").stdout.strip()
        with self.assertRaises(tasks.TaskError) as caught:
            tasks._commit_paths(str(self.root), ["a.txt"], "wf: includeif signing")
        self.assertEqual(caught.exception.code, "WF_PERSISTENCE_FAILED")
        self.assertEqual(git(self.root, "rev-parse", "HEAD").stdout.strip(), before)

    def test_global_includeif_gitdir_signing_failure_keeps_head(self):
        """本机全局配置按仓库目录 includeIf 启用签名时，临时提交同样生效。"""
        import tempfile as _tempfile
        from unittest import mock as _mock

        home = Path(_tempfile.mkdtemp(prefix="wf-home-"))
        self.addCleanup(__import__("shutil").rmtree, str(home), True)
        self._write_fake_gpg(exit_code=1)
        signing = home / "signing.inc"
        signing.write_text(
            "[commit]\n\tgpgSign = true\n"
            f"[gpg]\n\tprogram = {self.root / 'fake-gpg'}\n"
            "[user]\n\tsigningKey = test-key\n", encoding="utf-8")
        gitdir = os.path.realpath(self.root / ".git")
        (home / ".gitconfig").write_text(
            f'[includeIf "gitdir:{gitdir}"]\n\tpath = {signing}\n', encoding="utf-8")
        (self.root / "a.txt").write_text("global conditional signing\n", encoding="utf-8")
        before = git(self.root, "rev-parse", "HEAD").stdout.strip()
        with _mock.patch.dict(os.environ, {"HOME": str(home)}):
            with self.assertRaises(tasks.TaskError) as caught:
                tasks._commit_paths(str(self.root), ["a.txt"], "wf: global includeif")
        self.assertEqual(caught.exception.code, "WF_PERSISTENCE_FAILED")
        self.assertEqual(git(self.root, "rev-parse", "HEAD").stdout.strip(), before)

    def test_valueless_boolean_gpgsign_failure_keeps_head(self):
        """无值布尔项 `gpgSign` 等价于 true，临时提交上下文不得丢掉签名要求。"""
        self._write_fake_gpg(exit_code=1)
        with open(self.root / ".git" / "config", "a", encoding="utf-8") as handle:
            handle.write(
                "[commit]\n\tgpgSign\n"
                f"[gpg]\n\tprogram = {self.root / 'fake-gpg'}\n"
                "[user]\n\tsigningKey = test-key\n")
        self.assertEqual(git(self.root, "config", "--type=bool", "--get",
                             "commit.gpgSign").stdout.strip(), "true")
        (self.root / "a.txt").write_text("valueless bool signing\n", encoding="utf-8")
        before = git(self.root, "rev-parse", "HEAD").stdout.strip()
        with self.assertRaises(tasks.TaskError) as caught:
            tasks._commit_paths(str(self.root), ["a.txt"], "wf: valueless gpgsign")
        self.assertEqual(caught.exception.code, "WF_PERSISTENCE_FAILED")
        self.assertEqual(git(self.root, "rev-parse", "HEAD").stdout.strip(), before)

    def test_env_selected_global_config_includeif_signing_failure(self):
        """GIT_CONFIG_GLOBAL 指定的本机配置也按真实仓库上下文解析 includeIf。"""
        import tempfile as _tempfile
        from unittest import mock as _mock

        home = Path(_tempfile.mkdtemp(prefix="wf-env-home-"))
        self.addCleanup(__import__("shutil").rmtree, str(home), True)
        self._write_fake_gpg(exit_code=1)
        signing = home / "signing.inc"
        signing.write_text(
            "[commit]\n\tgpgSign = true\n"
            f"[gpg]\n\tprogram = {self.root / 'fake-gpg'}\n"
            "[user]\n\tsigningKey = test-key\n", encoding="utf-8")
        gitdir = os.path.realpath(self.root / ".git")
        custom_global = home / "custom-global.cfg"
        custom_global.write_text(
            f'[includeIf "gitdir:{gitdir}"]\n\tpath = {signing}\n', encoding="utf-8")
        (self.root / "a.txt").write_text("env selected global config\n", encoding="utf-8")
        before = git(self.root, "rev-parse", "HEAD").stdout.strip()
        with _mock.patch.dict(os.environ, {"GIT_CONFIG_GLOBAL": str(custom_global)}):
            with self.assertRaises(tasks.TaskError) as caught:
                tasks._commit_paths(str(self.root), ["a.txt"], "wf: env global")
        self.assertEqual(caught.exception.code, "WF_PERSISTENCE_FAILED")
        self.assertEqual(git(self.root, "rev-parse", "HEAD").stdout.strip(), before)

    def test_real_hook_sees_caller_git_config_environment(self):
        """临时提交的隔离配置不得泄漏进真实 hook：hook 看到的身份配置与原生 Git 一致。"""
        home = Path(tempfile.mkdtemp(prefix="wf-hook-home-"))
        self.addCleanup(shutil.rmtree, str(home), True)
        custom_global = home / "custom-global.cfg"
        custom_global.write_text(
            "[user]\n"
            "\temail = env-hook@example.invalid\n"
            "\tname = Env Hook\n"
            "[wf]\n"
            "\thookmarker = from-global\n", encoding="utf-8")
        # 身份只来自调用方选定的全局配置，仓库本地不再提供。
        git(self.root, "config", "--unset", "user.email")
        git(self.root, "config", "--unset", "user.name")
        seen = self.root / ".git" / "hook-seen"
        post_seen = self.root / ".git" / "hook-post-seen"
        hook = self.root / ".git" / "hooks" / "pre-commit"
        hook.write_text(
            "#!/bin/sh\n"
            "email=$(git config --get user.email) || exit 1\n"
            "marker=$(git config --get wf.hookmarker) || exit 1\n"
            "[ \"$email\" = env-hook@example.invalid ] || exit 1\n"
            "[ \"$marker\" = from-global ] || exit 1\n"
            f"printf '%s\\n%s\\n' \"$email\" \"$marker\" > '{seen}'\n",
            encoding="utf-8")
        hook.chmod(hook.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
        post = self.root / ".git" / "hooks" / "post-commit"
        post.write_text(
            "#!/bin/sh\n"
            "marker=$(git config --get wf.hookmarker) || exit 1\n"
            f"printf '%s\\n' \"$marker\" >> '{post_seen}'\n",
            encoding="utf-8")
        post.chmod(post.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
        env = self._git_env()
        env["HOME"] = str(home)
        env["GIT_CONFIG_GLOBAL"] = str(custom_global)
        (self.root / "a.txt").write_text("wf hook env\n", encoding="utf-8")
        with mock.patch.dict(os.environ, env, clear=True):
            result = tasks._commit_paths(str(self.root), ["a.txt"], "wf: hook env")
        self.assertTrue(result.get("committed"), result)
        self.assertEqual(seen.read_text(encoding="utf-8").splitlines(),
                         ["env-hook@example.invalid", "from-global"])
        self.assertEqual(post_seen.read_text(encoding="utf-8").splitlines(), ["from-global"])
        self.assertEqual(git(self.root, "log", "-1", "--format=%ae").stdout.strip(),
                         "env-hook@example.invalid")

        # 同一配置下原生 git commit 得到一致结论（相同身份、相同 hook 检查）。
        (self.root / "a.txt").write_text("native hook env\n", encoding="utf-8")
        native = subprocess.run(
            ["git", "commit", "-m", "native hook env", "--", "a.txt"],
            cwd=self.root, capture_output=True, text=True, env=env, check=False)
        self.assertEqual(native.returncode, 0, native.stderr)
        self.assertEqual(git(self.root, "log", "-1", "--format=%ae").stdout.strip(),
                         "env-hook@example.invalid")
        self.assertEqual(post_seen.read_text(encoding="utf-8").splitlines(),
                         ["from-global", "from-global"])

    def test_real_hook_does_not_inherit_temporary_config_isolation(self):
        """调用方未设置的配置变量不得带着临时提交的隔离值进入真实 hook。"""
        hook = self.root / ".git" / "hooks" / "pre-commit"
        hook.write_text(
            "#!/bin/sh\n"
            "for key in GIT_CONFIG GIT_CONFIG_GLOBAL GIT_CONFIG_SYSTEM "
            "GIT_CONFIG_NOSYSTEM GIT_CONFIG_COUNT GIT_CONFIG_PARAMETERS; do\n"
            "  eval \"present=\\${$key+x}\"\n"
            "  if [ \"$present\" = x ]; then\n"
            "    printf '%s\\n' \"$key\" > .git/hook-leaked-env\n"
            "    exit 1\n"
            "  fi\n"
            "done\n",
            encoding="utf-8")
        hook.chmod(hook.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
        env = self._git_env()
        env["HOME"] = tempfile.mkdtemp(prefix="wf-hook-empty-home-")
        self.addCleanup(shutil.rmtree, env["HOME"], True)
        (self.root / "a.txt").write_text("hook clean env\n", encoding="utf-8")
        with mock.patch.dict(os.environ, env, clear=True):
            result = tasks._commit_paths(str(self.root), ["a.txt"], "wf: hook clean env")
        self.assertTrue(result.get("committed"), result)
        leaked = self.root / ".git" / "hook-leaked-env"
        self.assertFalse(leaked.exists(),
                         leaked.read_text(encoding="utf-8") if leaked.exists() else "")

    def test_real_hook_sees_caller_config_count_parameters(self):
        """调用方 COUNT/KEY/VALUE 与 PARAMETERS 配置在真实 hook 生效，且敏感值不落盘。"""
        post_seen = self.root / ".git" / "post-config-seen"
        hook = self.root / ".git" / "hooks" / "pre-commit"
        hook.write_text(
            "#!/bin/sh\n"
            "marker=$(git config --get wf.countmarker) || exit 1\n"
            "params=$(git config --get wf.parammarker) || exit 1\n"
            "[ \"$marker\" = from-count ] || exit 1\n"
            "[ \"$params\" = from-params ] || exit 1\n"
            "if env | grep -q '^WFLIB_HOOK_CONFIG_'; then exit 1; fi\n",
            encoding="utf-8")
        hook.chmod(hook.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
        post = self.root / ".git" / "hooks" / "post-commit"
        post.write_text(
            "#!/bin/sh\n"
            "marker=$(git config --get wf.countmarker) || exit 1\n"
            "params=$(git config --get wf.parammarker) || exit 1\n"
            f"printf '%s\\n%s\\n' \"$marker\" \"$params\" > '{post_seen}'\n",
            encoding="utf-8")
        post.chmod(post.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
        secret = "Authorization: Bearer wf-super-secret-hook-value"
        env = self._git_env()
        env["HOME"] = tempfile.mkdtemp(prefix="wf-hook-count-home-")
        self.addCleanup(shutil.rmtree, env["HOME"], True)
        env["GIT_CONFIG_COUNT"] = "2"
        env["GIT_CONFIG_KEY_0"] = "wf.countmarker"
        env["GIT_CONFIG_VALUE_0"] = "from-count"
        env["GIT_CONFIG_KEY_1"] = "http.extraHeader"
        env["GIT_CONFIG_VALUE_1"] = secret
        env["GIT_CONFIG_PARAMETERS"] = "'wf.parammarker=from-params'"
        (self.root / "a.txt").write_text("hook count env\n", encoding="utf-8")
        captured = {}
        original = tasks._prepare_commit_hooks

        def spy(*args, **kwargs):
            hooks_dir = original(*args, **kwargs)
            for name in sorted(os.listdir(hooks_dir)):
                captured[name] = Path(hooks_dir, name).read_text(encoding="utf-8")
            return hooks_dir

        with mock.patch.object(tasks, "_prepare_commit_hooks", side_effect=spy):
            with mock.patch.dict(os.environ, env, clear=True):
                result = tasks._commit_paths(str(self.root), ["a.txt"],
                                             "wf: hook count env")
        self.assertTrue(result.get("committed"), result)
        self.assertEqual(post_seen.read_text(encoding="utf-8").splitlines(),
                         ["from-count", "from-params"])
        self.assertIn("pre-commit", captured)
        self.assertIn("post-commit", captured)
        for name, text in captured.items():
            self.assertNotIn(secret, text, f"{name} 泄漏配置值")
            self.assertNotIn("from-count", text, f"{name} 泄漏配置值")
            self.assertNotIn("from-params", text, f"{name} 泄漏 GIT_CONFIG_PARAMETERS 值")
            self.assertIn("GIT_CONFIG_VALUE_1", text,
                          f"{name} 应只引用载体变量名，不写值")

    def test_branch_aware_hooks_see_real_branch(self):
        git(self.root, "checkout", "-q", "-b", "feature-x")
        marker = self.root / ".git" / "hook-branch"
        hook_body = (
            "#!/bin/sh\n"
            "branch=$(git symbolic-ref --short HEAD 2>/dev/null) || exit 1\n"
            f"[ \"$branch\" = 'feature-x' ] || exit 1\n"
            f"printf '%s\\n' \"$branch\" >> '{marker}'\n"
        )
        for name in ("pre-commit", "commit-msg"):
            hook = self.root / ".git" / "hooks" / name
            hook.write_text(hook_body, encoding="utf-8")
            hook.chmod(hook.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
        (self.root / "a.txt").write_text("branch aware\n", encoding="utf-8")
        result = tasks._commit_paths(str(self.root), ["a.txt"], "wf: branch hook")
        self.assertTrue(result.get("committed"), result)
        self.assertEqual(marker.read_text(encoding="utf-8").splitlines(),
                         ["feature-x", "feature-x"])
        self.assertEqual(git(self.root, "symbolic-ref", "--short", "HEAD").stdout.strip(),
                         "feature-x")


if __name__ == "__main__":
    unittest.main()
