"""後追いレビューの印 (skills/pacing-dev-workflows/scripts/sweep_mark.py) を確かめる。"""
from __future__ import annotations

import os
import pathlib
import subprocess
import sys
import tempfile
import unittest

SCRIPT = pathlib.Path(__file__).resolve().parent.parent / "skills/pacing-dev-workflows/scripts/sweep_mark.py"
ENV = {**{k: v for k, v in os.environ.items() if not k.startswith("GIT_")},
       "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid", "GIT_COMMITTER_NAME": "t",
       "GIT_COMMITTER_EMAIL": "t@example.invalid", "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_SYSTEM": os.devnull}


class SweepMark(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.repo = str(pathlib.Path(self._tmp.name).resolve() / "r")
        os.mkdir(self.repo)
        self.git("init", "-q", "-b", "main")
        self.first = self.commit("a")

    def git(self, *a: str) -> str:
        return subprocess.run(["git", "-C", self.repo, *a], capture_output=True, text=True, check=True, env=ENV).stdout.strip()

    def commit(self, name: str) -> str:
        pathlib.Path(self.repo, name).write_text(name, encoding="utf-8")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", name)
        return self.git("rev-parse", "HEAD")

    def run_script(self, *a: str) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, str(SCRIPT), *a], capture_output=True, text=True, timeout=60, env=ENV)

    def refs(self) -> str:
        return self.git("for-each-ref")

    def test_status_without_a_mark(self) -> None:
        p = self.run_script("status", "--repo", self.repo)
        self.assertEqual(p.returncode, 0)
        self.assertIn("印がありません", p.stdout.splitlines()[0])

    def test_set_then_status_counts_non_merge_commits(self) -> None:
        self.assertEqual(self.run_script("set", self.first, "--repo", self.repo).returncode, 0)
        self.assertEqual(self.git("rev-parse", "refs/dev-review/reviewed"), self.first)
        self.assertEqual(self.run_script("status", "--repo", self.repo).stdout.splitlines()[0], "未レビューのコミット: 0 件")
        self.git("checkout", "-q", "-b", "side")
        self.commit("b")
        self.git("checkout", "-q", "main")
        tip_before = self.commit("c")
        self.git("merge", "-q", "--no-ff", "-m", "merge", "side")
        out = self.run_script("status", "--repo", self.repo).stdout.splitlines()
        self.assertEqual(out[0], "未レビューのコミット: 2 件")           # merge commit は数えない
        self.assertIn(f"base={self.first} head={self.git('rev-parse', 'HEAD')}", out[1])
        self.assertIn("未レビューのコミット: 1 件", self.run_script("status", "--repo", self.repo, "--head", tip_before).stdout)

    def test_due_notice(self) -> None:
        self.run_script("set", "HEAD", "--repo", self.repo)
        for i in range(10):
            self.commit(f"f{i}")
        self.assertEqual(self.run_script("status", "--repo", self.repo).stdout.splitlines()[0],
                         "未レビューのコミット: 10 件 (後追いレビューを流す目安を超えています)")

    def test_mark_that_is_not_an_ancestor(self) -> None:
        self.git("checkout", "-q", "-b", "side")
        other = self.commit("b")
        self.git("checkout", "-q", "main")
        self.commit("c")
        self.run_script("set", other, "--repo", self.repo)
        p = self.run_script("status", "--repo", self.repo)
        self.assertEqual(p.returncode, 0)
        self.assertIn("祖先ではありません", p.stdout)

    def test_unreadable_revisions_change_nothing(self) -> None:
        self.run_script("set", self.first, "--repo", self.repo)
        before = self.refs()
        blob = self.git("rev-parse", "HEAD:a")
        for rev in ("nosuch", blob, "", "HEAD^{tree}"):
            with self.subTest(rev=rev):
                p = self.run_script("set", rev, "--repo", self.repo)
                self.assertEqual(p.returncode, 1, p.stdout)
        for argv in (("set", "--repo", self.repo, "--", "--all"), ("set", "--repo", self.repo, "--", "-d")):
            with self.subTest(argv=argv):
                self.assertNotEqual(self.run_script(*argv).returncode, 0)
        self.assertEqual(self.refs(), before)
        for head in ("--all", "-n1", "nosuch", ""):
            with self.subTest(head=head):
                p = self.run_script("status", "--repo", self.repo, f"--head={head}")
                self.assertEqual(p.returncode, 0)
                self.assertIn("読めません", p.stdout)
        self.assertEqual(self.refs(), before)

    def test_not_a_repository(self) -> None:
        p = self.run_script("status", "--repo", self._tmp.name)
        self.assertEqual(p.returncode, 0)
        self.assertEqual(self.run_script("set", "HEAD", "--repo", self._tmp.name).returncode, 1)


if __name__ == "__main__":
    unittest.main()
