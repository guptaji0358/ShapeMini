"""git-commit-push against throwaway repositories with a local bare 'origin'. Never touches this project."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "automation" / "scripts" / "git_auto.py"


class GitAutoTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.repo = Path(tmp.name, "work")
        origin = Path(tmp.name, "origin.git")
        self.git("init", "--bare", "-b", "main", str(origin), cwd=tmp.name)
        self.git("init", "-b", "main", str(self.repo), cwd=tmp.name)
        for key, value in (("user.name", "Test"), ("user.email", "test@example.invalid"), ("commit.gpgsign", "false")):
            self.git("config", key, value)
        (self.repo / "a.txt").write_text("one\n")
        self.git("add", "a.txt")
        self.git("commit", "-m", "first")
        self.git("remote", "add", "origin", str(origin))
        self.git("push", "-u", "origin", "main")
        (self.repo / "a.txt").write_text("two\n")

    def git(self, *args, cwd=None):
        return subprocess.run(["git", *args], cwd=cwd or self.repo, check=True, capture_output=True, text=True).stdout.strip()

    def run_it(self, **req):
        body = {"paths": ["a.txt"], "message": "change a", "push": False, **req}
        return subprocess.run([sys.executable, "-I", str(SCRIPT)], input=json.dumps(body), capture_output=True,
                              text=True, env={**os.environ, "LIAS_PROJECT_ROOT": str(self.repo)})

    def push_it(self, **req):
        return self.run_it(**{"push": True, "push_branch": "main", "expected_unpushed": 1, **req})

    def assert_refused(self, proc, text):
        self.assertEqual(proc.returncode, 1, proc.stdout)
        self.assertIn(text, proc.stderr)

    def assert_untouched(self):
        self.assertEqual(self.git("rev-parse", "HEAD"), self.git("rev-parse", "origin/main"))

    def test_commit_only(self):
        proc = self.run_it()
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertFalse(json.loads(proc.stdout)["pushed"])
        self.assertEqual(self.git("rev-list", "--count", "origin/main..HEAD"), "1")

    def test_commit_and_push(self):
        proc = self.push_it()
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(self.git("ls-remote", "origin", "refs/heads/main").split()[0], self.git("rev-parse", "HEAD"))

    def test_only_named_paths_are_committed(self):
        (self.repo / "b.txt").write_text("private\n")
        self.assertEqual(self.run_it().returncode, 0)
        self.assertEqual(self.git("status", "--porcelain"), "?? b.txt")

    def test_other_staged_files_stop_it(self):
        (self.repo / "b.txt").write_text("staged\n")
        self.git("add", "b.txt")
        self.assert_refused(self.run_it(), "already staged")
        self.assert_untouched()

    def test_wrong_branch(self):
        self.assert_refused(self.push_it(push_branch="other"), "not the checked-out branch")
        self.assert_untouched()

    def test_wrong_count(self):
        self.assert_refused(self.push_it(expected_unpushed=2), "expected 2")
        self.assert_untouched()

    def test_earlier_commit_outside_paths_blocks_the_push(self):
        (self.repo / "b.txt").write_text("earlier\n")
        self.git("add", "b.txt")
        self.git("commit", "-m", "unapproved")
        head = self.git("rev-parse", "HEAD")
        self.assert_refused(self.push_it(expected_unpushed=2), "outside the named paths")
        self.assertEqual(self.git("rev-parse", "HEAD"), head)

    def test_broad_paths(self):
        for bad in (".", "-A", "*", "../x", "src/../..", ".git/config", ":(top)"):
            with self.subTest(path=bad):
                self.assert_refused(self.run_it(paths=[bad]), "invalid path")

    def test_push_flag_is_required(self):
        self.assert_refused(self.run_it(push=None), "push is required")
        self.assert_untouched()


if __name__ == "__main__":
    unittest.main()
