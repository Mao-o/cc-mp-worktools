"""同梱スクリプト (loopctl.py / test_inventory.py) が、引数や置き場所の誤りで壊す・誤るのを防ぐ回帰テスト。

どれも一時ディレクトリの中に写して流す。git と subprocess を使うので、git が無い環境では飛ばす。
"""
from __future__ import annotations

import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import unittest

SCRIPTS = (pathlib.Path(__file__).resolve().parent.parent
           / "skills/designing-autonomous-loops/scripts")
LOOPCTL = SCRIPTS / "loopctl.py"
INVENTORY = SCRIPTS / "test_inventory.py"

GIT_ENV = {
    **os.environ,
    "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid",
    "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid",
    "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_SYSTEM": os.devnull,
}


def run(cmd: list[str], cwd: pathlib.Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(cmd, cwd=str(cwd), env=GIT_ENV, capture_output=True, text=True)


@unittest.skipUnless(shutil.which("git"), "git が無い")
class LoopctlIntegrateLaneName(unittest.TestCase):
    def setUp(self) -> None:
        self._td = tempfile.TemporaryDirectory()
        self.addCleanup(self._td.cleanup)
        base = pathlib.Path(self._td.name).resolve()
        origin = base / "origin.git"
        self.proj = base / "proj"
        for cmd, cwd in (
            (["git", "init", "-q", "--bare", "-b", "main", str(origin)], base),
            (["git", "init", "-q", "-b", "main", str(self.proj)], base),
        ):
            self.assertEqual(run(cmd, cwd).returncode, 0)
        (self.proj / "a.txt").write_text("a\n", encoding="utf-8")
        for cmd in (
            ["git", "add", "a.txt"],
            ["git", "commit", "-q", "-m", "init"],
            ["git", "remote", "add", "origin", str(origin)],
            ["git", "push", "-q", "origin", "main"],
        ):
            r = run(cmd, self.proj)
            self.assertEqual(r.returncode, 0, r.stderr)
        self.sha = run(["git", "rev-parse", "HEAD"], self.proj).stdout.strip()
        tools = self.proj / ".claude/loop/tools"
        tools.mkdir(parents=True)
        self.ctl = tools / "loopctl.py"
        shutil.copy(LOOPCTL, self.ctl)
        self.msg = base / "msg.txt"
        self.msg.write_text("merge\n", encoding="utf-8")
        self.victim = self.proj / "victim"
        self.victim.mkdir()
        (self.victim / "keep.txt").write_text("keep\n", encoding="utf-8")

    def integrate(self, lane: str) -> subprocess.CompletedProcess[str]:
        return run([sys.executable, str(self.ctl), "integrate", lane, self.sha, "loop/x",
                    "--scope", "root", "--msg-file", str(self.msg), "--dry-run"], self.proj)

    def test_lane_with_parent_refs_is_rejected_and_nothing_is_removed(self) -> None:
        r = self.integrate("x/../../../../victim")
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertIn("lane 名", r.stderr)
        self.assertEqual((self.victim / "keep.txt").read_text(encoding="utf-8"), "keep\n")

    def test_lane_with_slash_or_dots_is_rejected(self) -> None:
        for lane in ("a/b", "..", "a..b", "-a", ""):
            with self.subTest(lane=lane):
                self.assertEqual(self.integrate(lane).returncode, 2)
        self.assertTrue((self.victim / "keep.txt").exists())

    def test_plain_lane_passes_dry_run(self) -> None:
        r = self.integrate("1202-adev-1")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("DRY-RUN OK", r.stdout)
        self.assertTrue((self.victim / "keep.txt").exists())


class LoopctlLocation(unittest.TestCase):
    def test_refuses_to_run_outside_loop_tools_dir(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td).resolve()
            scripts = base / "skills/x/scripts"
            scripts.mkdir(parents=True)
            ctl = scripts / "loopctl.py"
            shutil.copy(LOOPCTL, ctl)
            before = sorted(p.relative_to(base).as_posix() for p in base.rglob("*"))
            for sub in (["status"], ["docs-snapshot"], ["event", "l", "note"]):
                with self.subTest(sub=sub):
                    r = run([sys.executable, "-B", str(ctl), *sub], scripts)
                    self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
                    self.assertIn(".claude/loop/tools/", r.stderr)
            after = sorted(p.relative_to(base).as_posix() for p in base.rglob("*"))
            self.assertEqual(before, after)

    def test_help_still_works_anywhere(self) -> None:
        r = run([sys.executable, "-B", str(LOOPCTL), "--help"], SCRIPTS)
        self.assertEqual(r.returncode, 0)
        self.assertIn("integrate", r.stdout)


class InventoryTiming(unittest.TestCase):
    def setUp(self) -> None:
        self._td = tempfile.TemporaryDirectory()
        self.addCleanup(self._td.cleanup)
        self.pkg = pathlib.Path(self._td.name).resolve() / "pkg"
        (self.pkg / "tests").mkdir(parents=True)
        (self.pkg / "mymod.py").write_text("VALUE = 1\n", encoding="utf-8")
        (self.pkg / "tests/test_a.py").write_text(
            "import unittest\nimport mymod\n\n\nclass T(unittest.TestCase):\n"
            "    def test_f(self):\n        self.assertEqual(mymod.VALUE, 1)\n", encoding="utf-8")

    def timing(self) -> subprocess.CompletedProcess[str]:
        return run([sys.executable, "-B", str(INVENTORY), "timing", str(self.pkg)], self.pkg)

    def test_imports_from_package_root_like_unittest_discover(self) -> None:
        r = self.timing()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("test_a.T.test_f", r.stdout)
        self.assertNotIn("_FailedTest", r.stdout)
        self.assertNotIn("失敗・エラー", r.stdout)

    def test_leaves_no_file_in_package_root_and_ignores_stale_result(self) -> None:
        stale = self.pkg / ".timing.json"
        stale.write_text('{"wall": 9.9, "records": [["stale.test", 9.9, "ok"]]}', encoding="utf-8")
        r = self.timing()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertNotIn("stale.test", r.stdout)
        names = sorted(p.name for p in self.pkg.iterdir())
        self.assertEqual(names, [".timing.json", "mymod.py", "tests"])
        self.assertIn("stale.test", stale.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
