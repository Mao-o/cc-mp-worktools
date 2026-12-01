"""同梱スクリプト (loopctl.py / test_inventory.py) が、引数や置き場所の誤りで壊す・誤るのを防ぐ回帰テスト。

どれも一時ディレクトリの中に写して流す。git と subprocess を使うので、git が無い環境では飛ばす。
"""
from __future__ import annotations

import importlib.util
import json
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
        r = self.integrate("lane-1")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("DRY-RUN OK", r.stdout)
        self.assertTrue((self.victim / "keep.txt").exists())


@unittest.skipUnless(shutil.which("git"), "git が無い")
class LoopctlGuards(LoopctlIntegrateLaneName):
    """integrate の CI のゲート、cleanup の持ち主の確かめ、壊れた記録の読み飛ばし。"""

    test_lane_with_parent_refs_is_rejected_and_nothing_is_removed = None  # 親の検査は親で流す
    test_lane_with_slash_or_dots_is_rejected = None
    test_plain_lane_passes_dry_run = None

    def ctl_run(self, *args: str) -> subprocess.CompletedProcess[str]:
        return run([sys.executable, "-B", str(self.ctl), *args], self.proj)

    def test_ci_pass_cannot_be_written_by_hand(self) -> None:
        r = self.ctl_run("event", "lane1", "ci_pass", f"sha={self.sha}")
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertIn("ci-wait", r.stderr)
        events = self.proj / ".claude/loop/events.jsonl"
        self.assertFalse(events.exists() and "ci_pass" in events.read_text(encoding="utf-8"))
        r = self.ctl_run("integrate", "lane1", self.sha, "loop/lane1", "--scope", "root",
                         "--msg-file", str(self.msg))
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertIn("ci_pass が無い", r.stderr)

    def test_other_events_can_still_be_written(self) -> None:
        r = self.ctl_run("event", "lane1", "note", "k=v")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def _user_worktree(self, name: str) -> pathlib.Path:
        wt = self.proj.parent / name
        r = run(["git", "worktree", "add", "-q", "-b", f"feature/{name}", str(wt)], self.proj)
        self.assertEqual(r.returncode, 0, r.stderr)
        (wt / "wip.txt").write_text("wip\n", encoding="utf-8")
        return wt

    def test_cleanup_force_refuses_worktree_not_recorded_as_a_lane(self) -> None:
        wt = self._user_worktree("user-work")
        r = self.ctl_run("cleanup", str(wt), "--force")
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertIn("wt=", r.stderr)
        self.assertEqual((wt / "wip.txt").read_text(encoding="utf-8"), "wip\n")
        branches = run(["git", "branch", "--list", "feature/user-work"], self.proj).stdout
        self.assertIn("feature/user-work", branches)

    def test_cleanup_force_removes_recorded_lane_worktree(self) -> None:
        wt = self._user_worktree("lane1")
        self.assertEqual(self.ctl_run("event", "lane1", "dispatched", f"wt={wt}").returncode, 0)
        r = self.ctl_run("cleanup", str(wt), "--force")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertFalse(wt.exists())

    def test_status_skips_lines_that_are_not_event_objects(self) -> None:
        self.assertEqual(self.ctl_run("event", "lane1", "dispatched").returncode, 0)
        events = self.proj / ".claude/loop/events.jsonl"
        with events.open("a", encoding="utf-8") as f:
            f.write('["hand", "written"]\n{"lane": "x"}\nnot json\n')
        for sub in ("status", "report"):
            with self.subTest(sub=sub):
                r = self.ctl_run(sub)
                self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
                self.assertNotIn("Traceback", r.stderr)
                self.assertEqual(r.stderr.count("WARN"), 3)


    def _ci_pass(self, lane: str, sha: str) -> None:
        """ci-wait が書く形の記録 (event では書けないので直接書く)。"""
        ev = {"ts": "2026-01-01T00:00:00Z", "lane": lane, "type": "ci_pass", "data": {"run": "1", "sha": sha}}
        with (self.proj / ".claude/loop/events.jsonl").open("a", encoding="utf-8") as f:
            f.write(json.dumps(ev) + "\n")

    def test_integrate_takes_and_releases_the_merge_lock(self) -> None:
        self._ci_pass("lane1", self.sha)
        lock = self.proj / ".claude/loop/merge.lock"
        lock.write_text(str(os.getppid()), encoding="utf-8")
        args = ("integrate", "lane1", self.sha, "loop/lane1", "--scope", "root", "--msg-file", str(self.msg))
        r = self.ctl_run(*args)
        self.assertEqual(r.returncode, 6, r.stdout + r.stderr)
        self.assertEqual(lock.read_text(encoding="utf-8"), str(os.getppid()))
        lock.unlink()
        r = self.ctl_run(*args)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("MERGED", r.stdout)
        self.assertFalse(lock.exists())

    def test_ci_wait_refuses_a_run_not_started_by_ci_start(self) -> None:
        r = self.ctl_run("event", "lane1", "ci_started", "run=4242", f"sha={self.sha}")
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        # 本物の gh を呼ばない。偽物は success を返すので、検査が無ければ ci_pass が書かれる
        fake = self.proj.parent / "fakebin"
        fake.mkdir()
        view = json.dumps({"conclusion": "success", "headSha": self.sha, "jobs": []})
        (fake / "gh").write_text(f"#!/bin/sh\n[ \"$1 $2\" = \"run view\" ] && echo '{view}'\nexit 0\n",
                                 encoding="utf-8")
        (fake / "gh").chmod(0o755)
        r = subprocess.run([sys.executable, "-B", str(self.ctl), "ci-wait", "lane1", "4242"], cwd=str(self.proj),
                           env={**GIT_ENV, "PATH": f"{fake}{os.pathsep}{GIT_ENV['PATH']}"},
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertIn("ci-start", r.stderr)
        events = self.proj / ".claude/loop/events.jsonl"
        self.assertFalse(events.exists() and "ci_pass" in events.read_text(encoding="utf-8"))

    def test_scope_with_parent_refs_is_rejected(self) -> None:
        r = run([sys.executable, str(self.ctl), "integrate", "lane1", self.sha, "loop/x", "--scope", "../.claude",
                 "--msg-file", str(self.msg), "--dry-run"], self.proj)
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertIn("scope", r.stderr)

    def test_status_skips_rows_with_wrong_field_types(self) -> None:
        events = self.proj / ".claude/loop/events.jsonl"
        events.parent.mkdir(parents=True, exist_ok=True)
        events.write_text('{"ts": "x", "lane": "l", "type": "dispatched"}\n'
                          '{"ts": "2026-01-01T00:00:00Z", "lane": "l", "type": "dispatched", "data": "s"}\n'
                          '{"ts": "2026-01-01T00:00:00Z", "lane": ["l"], "type": "dispatched"}\n', encoding="utf-8")
        for sub in ("status", "report"):
            with self.subTest(sub=sub):
                r = self.ctl_run(sub)
                self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
                self.assertEqual(r.stderr.count("WARN"), 3)

    def test_cleanup_keeps_unmerged_branch_of_recorded_lane(self) -> None:
        wt = self._user_worktree("lane2")
        for cmd in (["git", "add", "wip.txt"], ["git", "commit", "-q", "-m", "wip"]):
            self.assertEqual(run(cmd, wt).returncode, 0)
        self.assertEqual(self.ctl_run("event", "lane2", "dispatched", f"wt={wt}").returncode, 0)
        r = self.ctl_run("cleanup", str(wt), "--force")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertFalse(wt.exists())
        self.assertIn("feature/lane2", run(["git", "branch", "--list", "feature/lane2"], self.proj).stdout)
        self.assertIn("残した", r.stdout)


class LoopctlMergeLock(unittest.TestCase):
    """integrate の排他。kill で残ったロック (pid が死んでいる) は取り直し、生きている pid のロックは取らない。"""

    def setUp(self) -> None:
        self._td = tempfile.TemporaryDirectory()
        self.addCleanup(self._td.cleanup)
        tools = pathlib.Path(self._td.name).resolve() / "proj/.claude/loop/tools"
        tools.mkdir(parents=True)
        shutil.copy(LOOPCTL, tools / "loopctl.py")
        spec = importlib.util.spec_from_file_location("loopctl_under_test", tools / "loopctl.py")
        self.mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.mod)
        self.lock = tools.parent / "merge.lock"

    @staticmethod
    def dead_pid() -> int:
        p = subprocess.Popen([sys.executable, "-c", "pass"])
        p.wait()
        return p.pid

    def test_acquire_and_release(self) -> None:
        self.assertEqual(self.mod.LOCK, self.lock)
        self.assertTrue(self.mod._lock_acquire())
        self.assertEqual(self.lock.read_text(encoding="utf-8"), str(os.getpid()))
        self.mod._lock_release()
        self.assertFalse(self.lock.exists())

    def test_lock_left_by_dead_process_is_taken_over(self) -> None:
        self.lock.write_text(str(self.dead_pid()), encoding="utf-8")
        self.assertTrue(self.mod._lock_acquire())
        self.assertEqual(self.lock.read_text(encoding="utf-8"), str(os.getpid()))

    def test_lock_held_by_live_process_is_not_taken(self) -> None:
        self.lock.write_text(str(os.getppid()), encoding="utf-8")
        self.assertFalse(self.mod._lock_acquire())
        self.assertEqual(self.lock.read_text(encoding="utf-8"), str(os.getppid()))
        self.mod._lock_release()  # 自分の物ではないロックは消さない
        self.assertTrue(self.lock.exists())

    def test_unreadable_lock_is_not_taken(self) -> None:
        self.lock.write_text("not a pid", encoding="utf-8")
        self.assertFalse(self.mod._lock_acquire())

    def test_script_does_not_depend_on_an_external_lock_tool(self) -> None:
        self.assertNotIn("merge-slot", LOOPCTL.read_text(encoding="utf-8"))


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


    def test_families_reads_files_with_a_coding_declaration(self) -> None:
        (self.pkg / "tests/test_latin.py").write_bytes(
            b"# -*- coding: latin-1 -*-\nimport unittest\n\n\nclass L(unittest.TestCase):\n"
            b"    def test_x(self):\n        self.assertEqual('\xe9', '\xe9')\n")
        r = run([sys.executable, "-B", str(INVENTORY), "families", str(self.pkg / "tests")], self.pkg)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertNotIn("Traceback", r.stderr)


if __name__ == "__main__":
    unittest.main()
