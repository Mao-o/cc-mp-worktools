"""同梱スクリプト (loopctl.py / test_inventory.py) が、引数や置き場所の誤りで壊す・誤るのを防ぐ回帰テスト。

どれも一時ディレクトリの中に写して流す。git と subprocess を使うので、git が無い環境では飛ばす。
"""
from __future__ import annotations

import contextlib
import errno
import importlib.util
import io
import json
import os
import pathlib
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import types
import unittest

try:
    import fcntl
except ImportError:  # Windows (この plugin は対象外)
    fcntl = None

SCRIPTS = (pathlib.Path(__file__).resolve().parent.parent
           / "skills/designing-autonomous-loops/scripts")
LOOPCTL = SCRIPTS / "loopctl.py"
INVENTORY = SCRIPTS / "test_inventory.py"


@contextlib.contextmanager
def held(path: pathlib.Path):
    """別の持ち主の代わりに merge.lock の flock を持つ。同じ process でも、別に開いた fd の flock は互いに排他になる。"""
    fd = os.open(path, os.O_RDWR | os.O_CREAT, 0o644)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield fd
    finally:
        os.close(fd)


class _Expired(Exception):
    pass


def is_free(path: pathlib.Path) -> bool:
    fd = os.open(path, os.O_RDWR | os.O_CREAT, 0o644)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        return False
    finally:
        os.close(fd)
    return True

GIT_ENV = {
    **{k: v for k, v in os.environ.items() if not k.startswith("GIT_")},  # 外側の GIT_DIR などで、外の repo に書かない
    "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid",
    "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid",
    "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_SYSTEM": os.devnull,
}


def run(cmd: list[str], cwd: pathlib.Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(cmd, cwd=str(cwd), env=GIT_ENV, capture_output=True, text=True)


def _must(cmd: list[str], cwd: pathlib.Path) -> str:
    """fixture の組み立て用。失敗したら、テストを走らせずに setUpClass で止める。"""
    r = run(cmd, cwd)
    if r.returncode != 0:
        raise RuntimeError(f"fixture の git が失敗した: {cmd}\n{r.stderr}")
    return r.stdout


@unittest.skipUnless(shutil.which("git"), "git が無い")
class LoopctlIntegrateLaneName(unittest.TestCase):
    """git の fixture (origin の bare リポジトリ + 1 commit を push した proj) は class で 1 回だけ作り、
    テストごとにその写しを渡す。テストが書くのは写しだけで、テンプレートのパスはテストに渡さない。"""

    _template_td: tempfile.TemporaryDirectory[str]
    _template: pathlib.Path
    _sha: str

    @classmethod
    def setUpClass(cls) -> None:
        cls._template_td = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls._template_td.cleanup)
        base = pathlib.Path(cls._template_td.name).resolve()
        origin = base / "origin.git"
        proj = base / "proj"
        _must(["git", "init", "-q", "--bare", "-b", "main", str(origin)], base)
        _must(["git", "init", "-q", "-b", "main", str(proj)], base)
        (proj / "a.txt").write_text("a\n", encoding="utf-8")
        for cmd in (
            ["git", "add", "a.txt"],
            ["git", "commit", "-q", "-m", "init"],
            ["git", "remote", "add", "origin", str(origin)],
            ["git", "push", "-q", "origin", "main"],
        ):
            _must(cmd, proj)
        cls._sha = _must(["git", "rev-parse", "HEAD"], proj).strip()
        tools = proj / ".claude/loop/tools"
        tools.mkdir(parents=True)
        shutil.copy(LOOPCTL, tools / "loopctl.py")
        (base / "msg.txt").write_text("merge\n", encoding="utf-8")
        victim = proj / "victim"
        victim.mkdir()
        (victim / "keep.txt").write_text("keep\n", encoding="utf-8")
        cls._template = base

    def setUp(self) -> None:
        self._td = tempfile.TemporaryDirectory()
        self.addCleanup(self._td.cleanup)
        base = pathlib.Path(self._td.name).resolve()
        shutil.copytree(self._template, base, symlinks=True, dirs_exist_ok=True)
        self.proj = base / "proj"
        # 写した proj の origin は、テンプレートの origin ではなく写しの origin を指させる
        r = run(["git", "remote", "set-url", "origin", str(base / "origin.git")], self.proj)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.sha = self._sha
        self.ctl = self.proj / ".claude/loop/tools/loopctl.py"
        self.msg = base / "msg.txt"
        self.victim = self.proj / "victim"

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
        # このレーンの branch は main と同じ commit で、merge 済みなので消える
        self.assertEqual(run(["git", "branch", "--list", "feature/lane1"], self.proj).stdout.strip(), "")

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

    def _lane_commit(self, name: str = "lane.txt", text: str = "lane\n") -> str:
        """origin/main の上にレーンの commit を 1 つ作る (main には入れない)。merge が空にならないので、
        integrate が main を進めたかどうかを origin の main で見分けられる。"""
        r = run(["git", "switch", "-q", "-c", "work/lane1"], self.proj)
        self.assertEqual(r.returncode, 0, r.stderr)
        (self.proj / name).write_text(text, encoding="utf-8")
        for cmd in (["git", "add", name], ["git", "commit", "-q", "-m", "lane"], ["git", "switch", "-q", "main"]):
            r = run(cmd, self.proj)
            self.assertEqual(r.returncode, 0, r.stderr)
        return run(["git", "rev-parse", "work/lane1"], self.proj).stdout.strip()

    def _origin_main(self) -> str:
        r = run(["git", "--git-dir", str(self.proj.parent / "origin.git"), "rev-parse", "refs/heads/main"],
                self.proj.parent)
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout.strip()

    def _watch_lock_from_hooks(self, lock: pathlib.Path) -> pathlib.Path:
        """integrate の作業中 (worktree add の post-checkout と main への pre-push) に、別の process から見て
        ロックが持たれているかを記録する。git hook は linked worktree からでも共通の git dir のものが走る。"""
        seen = self.proj.parent / "lock-seen.txt"
        probe = self.proj.parent / "lock-probe.py"
        probe.write_text("import fcntl, os, sys\n"
                         "fd = os.open(sys.argv[1], os.O_RDWR | os.O_CREAT, 0o644)\n"
                         "try:\n"
                         "    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)\n"
                         "    state = 'free'\n"
                         "except BlockingIOError:\n"
                         "    state = 'held'\n"
                         "with open(sys.argv[2], 'a', encoding='utf-8') as f:\n"
                         "    f.write(sys.argv[3] + ' ' + state + '\\n')\n", encoding="utf-8")
        hooks = self.proj / ".git/hooks"
        hooks.mkdir(exist_ok=True)
        for name in ("post-checkout", "pre-push"):
            argv = " ".join(shlex.quote(str(x)) for x in (sys.executable, probe, lock, seen, name))
            (hooks / name).write_text(f"#!/bin/sh\nexec {argv}\n", encoding="utf-8")
            (hooks / name).chmod(0o755)
        return seen

    @unittest.skipIf(fcntl is None, "fcntl が無い (Windows は対象外)")
    def test_integrate_does_nothing_while_another_holds_the_merge_lock(self) -> None:
        """BUSY なら worktree も merge も push もせずに exit 6 で返る (統合してから BUSY を返す形を区別する)。"""
        sha = self._lane_commit()
        self._ci_pass("lane1", sha)
        lock = self.proj / ".claude/loop/merge.lock"
        seen = self._watch_lock_from_hooks(lock)
        main_before = self._origin_main()
        args = ("integrate", "lane1", sha, "loop/lane1", "--scope", "root", "--msg-file", str(self.msg))
        with held(lock):
            try:  # 待ち続ける (BUSY で返らない) ときも suite を止めず FAIL に数える
                r = subprocess.run([sys.executable, "-B", str(self.ctl), *args], cwd=str(self.proj), env=GIT_ENV,
                                   capture_output=True, text=True, timeout=60)
            except subprocess.TimeoutExpired:
                self.fail("ロックを持たれている間の integrate が 60 秒で返らない")
            self.assertEqual(r.returncode, 6, r.stdout + r.stderr)
            self.assertIn("BUSY", r.stderr)
            self.assertNotIn("MERGED", r.stdout)
            self.assertEqual(self._origin_main(), main_before)
            self.assertFalse(seen.exists())
            self.assertNotIn('"merged"', (self.proj / ".claude/loop/events.jsonl").read_text(encoding="utf-8"))

    @unittest.skipIf(fcntl is None, "fcntl が無い (Windows は対象外)")
    def test_integrate_holds_the_merge_lock_from_checkout_to_push(self) -> None:
        """main を進める作業の間ずっとロックを持ち、終われば外す。BUSY と終了後だけを見るテストでは、
        取ってすぐ外す形や push の前に外す形と区別できない。"""
        sha = self._lane_commit()
        self._ci_pass("lane1", sha)
        lock = self.proj / ".claude/loop/merge.lock"
        seen = self._watch_lock_from_hooks(lock)
        main_before = self._origin_main()
        r = self.ctl_run("integrate", "lane1", sha, "loop/lane1", "--scope", "root", "--msg-file", str(self.msg))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("MERGED", r.stdout)
        self.assertNotEqual(self._origin_main(), main_before)
        self.assertTrue(seen.exists(), "hook が走っていない (空の検査にしない)")
        lines = seen.read_text(encoding="utf-8").splitlines()
        self.assertEqual(sorted(set(lines)), ["post-checkout held", "pre-push held"], lines)
        self.assertTrue(is_free(lock))
        # status / report はこの記録でレーンを終端とみなす (書かれないと稼働中のまま残る)
        self.assertIn('"merged"', (self.proj / ".claude/loop/events.jsonl").read_text(encoding="utf-8"))

    @unittest.skipIf(fcntl is None, "fcntl が無い (Windows は対象外)")
    def test_integrate_proceeds_over_a_leftover_lock_file(self) -> None:
        """kill などで残ったロックファイルは、中身が何でも integrate を止めない (BUSY を返し続けない)。"""
        self._ci_pass("lane1", self.sha)
        lock = self.proj / ".claude/loop/merge.lock"
        args = ("integrate", "lane1", self.sha, "loop/lane1", "--scope", "root", "--msg-file", str(self.msg))
        for content in (b"", b"not a pid", b"\xff\xfe", b"99999999999999999999", str(os.getppid()).encode()):
            with self.subTest(content=content):
                lock.write_bytes(content)
                r = self.ctl_run(*args)
                self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
                self.assertIn("MERGED", r.stdout)
                self.assertNotIn("Traceback", r.stderr)

    def test_without_fcntl_other_subcommands_work_and_integrate_stops(self) -> None:
        """fcntl の無い環境 (Windows) を import の失敗で再現する。integrate は BUSY ではなくエラーで止まる。"""
        boot = ("import runpy, sys\nsys.modules['fcntl'] = None\nsys.argv = sys.argv[1:]\n"
                "runpy.run_path(sys.argv[0], run_name='__main__')\n")
        r = run([sys.executable, "-B", "-c", boot, str(self.ctl), "status"], self.proj)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("稼働中のレーンなし", r.stdout)
        self._ci_pass("lane1", self.sha)
        r = run([sys.executable, "-B", "-c", boot, str(self.ctl), "integrate", "lane1", self.sha, "loop/lane1",
                 "--scope", "root", "--msg-file", str(self.msg)], self.proj)
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertIn("fcntl", r.stderr)
        self.assertNotIn("Traceback", r.stderr)
        self.assertNotIn("MERGED", r.stdout)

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

    def _recorded_worktree(self, name: str, state: str) -> pathlib.Path:
        """レーンの wt= として記録した worktree。state: unmerged (commit 済み・main に無い) / uncommitted (未 commit が
        ある・main と同じ commit) / clean (merge 済みで未 commit も無い)。"""
        wt = self._user_worktree(name)
        if state == "clean":
            (wt / "wip.txt").unlink()
        elif state == "unmerged":
            for cmd in (["git", "add", "wip.txt"], ["git", "commit", "-q", "-m", "wip"]):
                self.assertEqual(run(cmd, wt).returncode, 0)
        self.assertEqual(self.ctl_run("event", name, "dispatched", f"wt={wt}").returncode, 0)
        return wt

    def test_cleanup_without_force_keeps_unmerged_and_uncommitted_worktrees(self) -> None:
        for state, why in (("unmerged", "merged=False dirty=False"), ("uncommitted", "merged=True dirty=True")):
            with self.subTest(state=state):
                name = f"lane-{state}"
                wt = self._recorded_worktree(name, state)
                r = self.ctl_run("cleanup", str(wt))
                self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
                self.assertIn(why, r.stderr)
                self.assertEqual((wt / "wip.txt").read_text(encoding="utf-8"), "wip\n")
                self.assertIn(f"feature/{name}", run(["git", "branch", "--list", f"feature/{name}"], self.proj).stdout)

    def test_cleanup_without_force_removes_a_clean_merged_worktree(self) -> None:
        """既定で止めるだけのコードではないことの対照: merge 済みで未 commit も無ければ、--force なしで消える。"""
        wt = self._recorded_worktree("lane-clean", "clean")
        r = self.ctl_run("cleanup", str(wt))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertFalse(wt.exists())
        self.assertEqual(run(["git", "branch", "--list", "feature/lane-clean"], self.proj).stdout.strip(), "")

    def test_cleanup_never_removes_the_shared_checkout(self) -> None:
        self.assertEqual(self.ctl_run("event", "lane1", "dispatched", f"wt={self.proj}").returncode, 0)
        for extra in ((), ("--force",)):
            with self.subTest(extra=extra):
                r = self.ctl_run("cleanup", str(self.proj), *extra)
                self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
                self.assertIn("shared checkout は消さない", r.stderr)
                self.assertTrue((self.proj / "a.txt").exists())
                self.assertTrue((self.proj / ".git").is_dir())

    def _push_to_main(self, files: dict[str, str]) -> None:
        """origin の main に commit を 1 つ足す (レーンの土台より main を進める)。"""
        for name, text in files.items():
            (self.proj / name).parent.mkdir(parents=True, exist_ok=True)
            (self.proj / name).write_text(text, encoding="utf-8")
        for cmd in (["git", "add", *files], ["git", "commit", "-q", "-m", "main moves"],
                    ["git", "push", "-q", "origin", "main"]):
            r = run(cmd, self.proj)
            self.assertEqual(r.returncode, 0, r.stderr)

    def _lane_branch_on_origin(self) -> str:
        return run(["git", "ls-remote", "--heads", "origin", "loop/lane1"], self.proj).stdout.strip()

    def _assert_nothing_integrated(self, r: subprocess.CompletedProcess[str], code: int, marker: str,
                                   main_before: str) -> None:
        """integrate が code で止まったとき: 理由が出る・origin の main は動かない・merged を記録しない・
        レーンの branch は残る・ロックと作業 worktree は残らない。"""
        self.assertEqual(r.returncode, code, r.stdout + r.stderr)
        self.assertIn(marker, r.stderr)
        self.assertEqual(self._origin_main(), main_before)
        self.assertNotIn('"merged"', (self.proj / ".claude/loop/events.jsonl").read_text(encoding="utf-8"))
        self.assertNotEqual(self._lane_branch_on_origin(), "")
        self.assertTrue(is_free(self.proj / ".claude/loop/merge.lock"))
        self.assertFalse((self.proj / ".claude/loop/tmp/int-lane1").exists())

    def _integrate_ready(self, name: str = "lane.txt", text: str = "lane\n") -> tuple[str, ...]:
        """レーンの commit を作り、CI green を記録し、レーンの branch を origin に置く。integrate の引数。"""
        sha = self._lane_commit(name, text)
        self._ci_pass("lane1", sha)
        r = run(["git", "push", "-q", "origin", "work/lane1:refs/heads/loop/lane1"], self.proj)
        self.assertEqual(r.returncode, 0, r.stderr)
        return ("integrate", "lane1", sha, "loop/lane1", "--scope", "root", "--msg-file", str(self.msg))

    @unittest.skipIf(fcntl is None, "fcntl が無い (Windows は対象外)")
    def test_integrate_conflict_with_main_exits_3_and_pushes_nothing(self) -> None:
        args = self._integrate_ready("a.txt", "lane edit\n")
        self._push_to_main({"a.txt": "main edit\n"})
        main_before = self._origin_main()
        # git の merge の出力にも CONFLICT が出るので、loopctl が付ける文面で見る
        self._assert_nothing_integrated(self.ctl_run(*args), 3, "CONFLICT: origin/main", main_before)

    @unittest.skipIf(fcntl is None, "fcntl が無い (Windows は対象外)")
    def test_integrate_exits_4_when_the_checks_after_taking_main_fail(self) -> None:
        """main がレーンの土台より進んでいるときだけ、merge 結果に検査を回す。fixture には検査の script が無いので落ちる。
        script を main に置けば、同じ SHA がそのまま統合できる (落ちた原因は検査で、ロックも残らない)。"""
        args = self._integrate_ready()
        self._push_to_main({"b.txt": "main moved\n"})
        main_before = self._origin_main()
        r = self.ctl_run(*args)
        self._assert_nothing_integrated(r, 4, "main 取り込み後の検査が落ちた", main_before)
        self.assertIn("check_marketplace_entry_sync.py", r.stdout)
        self._push_to_main({f"scripts/{n}": "import sys\nsys.exit(0)\n"
                            for n in ("check_marketplace_entry_sync.py", "check_codex_manifest_version.py")})
        # shared checkout からは script を消す (検査が merge 結果ではなく shared checkout で回る形を通さない)
        self.assertEqual(run(["git", "reset", "-q", "--hard", "HEAD~1"], self.proj).returncode, 0)
        main_before = self._origin_main()
        r = self.ctl_run(*args)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("MERGED", r.stdout)
        self.assertNotEqual(self._origin_main(), main_before)
        self.assertEqual(self._lane_branch_on_origin(), "")  # 統合したレーンの branch は消す

    @unittest.skipIf(fcntl is None, "fcntl が無い (Windows は対象外)")
    def test_integrate_exits_5_after_main_push_is_rejected_twice(self) -> None:
        args = self._integrate_ready()
        attempts = self.proj.parent / "push-attempts.txt"
        hook = self.proj.parent / "origin.git/hooks/pre-receive"
        hook.parent.mkdir(exist_ok=True)  # git の template が無い環境では hooks/ が作られない
        hook.write_text(f"#!/bin/sh\necho x >> {shlex.quote(str(attempts))}\nexit 1\n", encoding="utf-8")
        hook.chmod(0o755)
        main_before = self._origin_main()
        r = self.ctl_run(*args)
        self._assert_nothing_integrated(r, 5, "2 回拒否された", main_before)
        self.assertTrue(attempts.exists(), "origin の hook が走っていない (空の検査にしない)")
        self.assertEqual(attempts.read_text(encoding="utf-8").splitlines(), ["x", "x"])  # 1 回で諦めず、3 回も試さない

    # ---- 終わらない検査・git は期限で止め、ロックを外して非 0 で終える

    def _ctl_run_bounded(self, *args: str) -> subprocess.CompletedProcess[str]:
        """期限が効かないと integrate は 300 秒待つ。それを suite の timeout (検出ではない) にせず、FAIL に数える。"""
        try:
            return subprocess.run([sys.executable, "-B", str(self.ctl), *args], cwd=str(self.proj), env=GIT_ENV,
                                  capture_output=True, text=True, timeout=90)
        except subprocess.TimeoutExpired:
            self.fail("期限を過ぎても integrate が終わらない (期限が効いていない)")

    def _short_timeout(self, name: str, seconds: int) -> None:
        """写した loopctl.py の期限の定数を縮める (本物の値は分単位で、テストが待てない)。"""
        text = self.ctl.read_text(encoding="utf-8")
        old = next(line for line in text.splitlines() if line.startswith(f"{name} = "))
        self.assertEqual(text.count(old + "\n"), 1)
        self.ctl.write_text(text.replace(old + "\n", f"{name} = {seconds}\n"), encoding="utf-8")

    def _hang_hook(self, hook: pathlib.Path) -> pathlib.Path:
        """呼ばれた回数を記録してから、終わらずに待つ git hook を置く。回数の記録先を返す。"""
        calls = self.proj.parent / f"{hook.name}-calls.txt"
        hook.parent.mkdir(parents=True, exist_ok=True)
        hook.write_text(f"#!/bin/sh\necho x >> {shlex.quote(str(calls))}\nsleep 300\n", encoding="utf-8")
        hook.chmod(0o755)
        return calls

    def _assert_pid_gone(self, pid_file: pathlib.Path) -> None:
        self.assertTrue(pid_file.exists(), "孫 process が起動していない (空の検査にしない)")
        pid = int(pid_file.read_text(encoding="utf-8"))
        for _ in range(50):
            try:
                os.kill(pid, 0)
            except ProcessLookupError:
                return
            time.sleep(0.1)
        os.kill(pid, signal.SIGKILL)
        self.fail("期限で止めたのに、検査が起こした孫 process が残っている")

    @unittest.skipIf(fcntl is None, "fcntl が無い (Windows は対象外)")
    def test_integrate_stops_a_hanging_check_at_its_deadline_and_the_next_one_is_not_busy(self) -> None:
        """終わらない検査は期限で止まり (孫 process ごと)、integrate は exit 4 でロックを外す。次の integrate は BUSY にならない。"""
        self._short_timeout("CHECK_TIMEOUT", 2)
        pid_file = self.proj.parent / "grandchild.pid"
        hang = ("import subprocess, sys, time\n"
                "g = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(300)'])\n"
                f"open({str(pid_file)!r}, 'w').write(str(g.pid))\n"
                "time.sleep(300)\n")
        ok = "import sys\nsys.exit(0)\n"
        args = self._integrate_ready()
        self._push_to_main({"scripts/check_marketplace_entry_sync.py": hang,
                            "scripts/check_codex_manifest_version.py": ok})
        main_before = self._origin_main()
        r = self._ctl_run_bounded(*args)
        self._assert_nothing_integrated(r, 4, "main 取り込み後の検査が落ちた", main_before)
        self.assertIn("TIMEOUT", r.stderr + r.stdout)
        self._assert_pid_gone(pid_file)
        self._push_to_main({"scripts/check_marketplace_entry_sync.py": ok})
        r = self._ctl_run_bounded(*args)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)  # 6 (BUSY) ではない
        self.assertIn("MERGED", r.stdout)

    @unittest.skipIf(fcntl is None, "fcntl が無い (Windows は対象外)")
    def test_integrate_stops_a_hanging_plugin_test_suite_at_its_deadline(self) -> None:
        """plugin の tests が終わらないときも、期限で止まって exit 4 (検査 script の期限とは別の呼び出し)。"""
        self._short_timeout("CHECK_TIMEOUT", 2)
        ok = "import sys\nsys.exit(0)\n"
        args = list(self._integrate_ready())
        args[args.index("--scope") + 1] = "pl"
        self._push_to_main({
            "plugins/pl/tests/test_hang.py": ("import time, unittest\n\n\nclass T(unittest.TestCase):\n"
                                              "    def test_hang(self):\n        time.sleep(300)\n"),
            "scripts/check_marketplace_entry_sync.py": ok,
            "scripts/check_codex_manifest_version.py": ok,
        })
        main_before = self._origin_main()
        r = self._ctl_run_bounded(*args)
        self._assert_nothing_integrated(r, 4, "main 取り込み後の検査が落ちた", main_before)
        self.assertIn("TIMEOUT", r.stdout + r.stderr)
        self.assertIn("[plugins/pl] exit 124", r.stdout)

    @unittest.skipIf(fcntl is None, "fcntl が無い (Windows は対象外)")
    def test_integrate_stops_a_hanging_main_push_without_retrying(self) -> None:
        """push が終わらないときは期限で止め、exit 5。届いたか分からないので、2 回目を試さない。"""
        self._short_timeout("GIT_TIMEOUT", 3)
        args = self._integrate_ready()
        calls = self._hang_hook(self.proj.parent / "origin.git/hooks/pre-receive")
        main_before = self._origin_main()
        r = self._ctl_run_bounded(*args)
        self._assert_nothing_integrated(r, 5, "期限内に終わらなかった", main_before)
        self.assertEqual(calls.read_text(encoding="utf-8").splitlines(), ["x"])

    @unittest.skipIf(fcntl is None, "fcntl が無い (Windows は対象外)")
    def test_integrate_stops_a_hanging_git_call_with_exit_2(self) -> None:
        """終了コードを見ずに流す git でない呼び出し (worktree add) も、既定の期限で止まる (exit 2)。"""
        self._short_timeout("GIT_TIMEOUT", 3)
        args = self._integrate_ready()
        self._hang_hook(self.proj / ".git/hooks/post-checkout")
        main_before = self._origin_main()
        r = self._ctl_run_bounded(*args)
        self._assert_nothing_integrated(r, 2, "TIMEOUT", main_before)

    @unittest.skipIf(fcntl is None, "fcntl が無い (Windows は対象外)")
    def test_integrate_stops_a_hanging_merge_instead_of_calling_it_a_conflict(self) -> None:
        """merge が終わらないとき、衝突 (exit 3) とは別に、期限切れとして止まる。"""
        self._short_timeout("GIT_TIMEOUT", 3)
        args = self._integrate_ready()
        self._hang_hook(self.proj / ".git/hooks/pre-merge-commit")
        main_before = self._origin_main()
        r = self._ctl_run_bounded(*args)
        self._assert_nothing_integrated(r, 2, "git merge が期限内に終わらなかった", main_before)
        self.assertNotIn("CONFLICT: origin/main", r.stderr)


@unittest.skipIf(fcntl is None, "fcntl が無い (Windows は対象外)")
class LoopctlMergeLock(unittest.TestCase):
    """integrate の排他 (merge.lock の flock)。ファイルの有無や中身ではなく、OS が持つロックだけで決まる。"""

    def setUp(self) -> None:
        self._td = tempfile.TemporaryDirectory()
        self.addCleanup(self._td.cleanup)
        self.tools = pathlib.Path(self._td.name).resolve() / "proj/.claude/loop/tools"
        self.tools.mkdir(parents=True)
        shutil.copy(LOOPCTL, self.tools / "loopctl.py")
        self.mod = self.load()
        self.lock = self.tools.parent / "merge.lock"

    def load(self) -> types.ModuleType:
        spec = importlib.util.spec_from_file_location("loopctl_under_test", self.tools / "loopctl.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod

    def acquire(self, mod: types.ModuleType | None = None) -> int | None:
        """_lock_acquire を期限つきで呼ぶ。変異で例外が漏れる・待ち続けるときも、ERROR ではなく FAIL に数える。"""
        def expire(signum: int, frame: object) -> None:
            raise _Expired("_lock_acquire が待ち続けた")  # TimeoutError は OSError なので、被検の except に捕まる
        old = signal.signal(signal.SIGALRM, expire)
        signal.setitimer(signal.ITIMER_REAL, 10)
        try:
            return (mod or self.mod)._lock_acquire()
        except BaseException as e:  # SystemExit を含む
            self.fail(f"_lock_acquire が例外を投げた: {e!r}")
        finally:
            signal.setitimer(signal.ITIMER_REAL, 0)
            signal.signal(signal.SIGALRM, old)

    def acquire_exit(self) -> tuple[object, str]:
        """die で止まるはずの呼び出し。終了コードと stderr を返す。"""
        err = io.StringIO()
        try:
            with contextlib.redirect_stderr(err):
                fd = self.mod._lock_acquire()
        except SystemExit as e:
            return e.code, err.getvalue()
        except BaseException as e:
            self.fail(f"die ではなく例外: {e!r}")
        if type(fd) is int:
            os.close(fd)
        self.fail(f"止まらずに {fd!r} を返した")

    def assertFd(self, fd: object) -> None:
        self.assertIs(type(fd), int, f"fd ではない: {fd!r}")  # bool (旧版の True) を fd と読まない

    @staticmethod
    def open_fds() -> int:
        return len(os.listdir("/dev/fd"))

    @staticmethod
    def dead_pid() -> int:
        p = subprocess.Popen([sys.executable, "-c", "pass"])
        p.wait()
        return p.pid

    def test_acquire_and_release(self) -> None:
        self.assertEqual(self.mod.LOCK, self.lock)
        self.assertFalse(self.lock.exists())
        fd = self.acquire()
        self.assertFd(fd)
        self.assertFalse(is_free(self.lock))
        self.assertIsNone(self.acquire(self.load()))  # 同じ loopctl の別の取り手も取れない
        self.mod._lock_release(fd)
        self.assertTrue(is_free(self.lock))

    def test_lock_held_by_another_holder_is_not_taken(self) -> None:
        """中身が死んだ pid でも、flock を持つ取り手がいれば取らない (pid で取り直すと 2 つが同時に持てた)。"""
        self.lock.write_text(str(self.dead_pid()), encoding="utf-8")
        with held(self.lock):
            before = self.open_fds()
            self.assertIsNone(self.acquire())
            self.assertEqual(self.open_fds(), before)  # 取れなかった fd は閉じる

    def test_leftover_lock_file_does_not_block(self) -> None:
        """kill で残ったファイルは、中身が何でも取れる (空・壊れた中身・範囲外の数・死んだ pid・別の process の pid)。"""
        for content in (b"", b"not a pid", b"\xff\xfe", b"99999999999999999999",
                        str(self.dead_pid()).encode(), str(os.getppid()).encode()):
            with self.subTest(content=content):
                self.lock.write_bytes(content)
                fd = self.acquire()
                self.assertFd(fd)
                self.mod._lock_release(fd)

    def test_release_keeps_the_file_so_a_late_opener_cannot_hold_too(self) -> None:
        """解放でファイルを消すと、消す前に開いた取り手と作り直した取り手が別のファイルに flock を取り、2 つが同時に持てる。"""
        first = self.acquire()
        self.assertFd(first)
        late = os.open(self.lock, os.O_RDWR)  # 開いた直後で、まだ flock を取っていない取り手
        self.addCleanup(os.close, late)
        self.mod._lock_release(first)
        second = self.acquire()
        self.assertFd(second)
        self.addCleanup(self.mod._lock_release, second)
        with self.assertRaises(BlockingIOError):
            fcntl.flock(late, fcntl.LOCK_EX | fcntl.LOCK_NB)

    def test_lock_is_freed_when_the_holder_is_killed(self) -> None:
        code = ("import importlib.util, sys, time\n"
                "s = importlib.util.spec_from_file_location('m', sys.argv[1])\n"
                "m = importlib.util.module_from_spec(s)\n"
                "s.loader.exec_module(m)\n"
                "print('held' if m._lock_acquire() is not None else 'busy', flush=True)\n"
                "time.sleep(60)\n")
        p = subprocess.Popen([sys.executable, "-B", "-c", code, str(self.tools / "loopctl.py")],
                             stdout=subprocess.PIPE, text=True)
        self.addCleanup(p.stdout.close)
        self.addCleanup(p.wait)
        self.addCleanup(p.kill)
        self.assertEqual(p.stdout.readline().strip(), "held")
        self.assertIsNone(self.acquire())
        p.kill()  # SIGKILL: 解放の処理は走らない
        p.wait()
        fd = self.acquire()
        self.assertFd(fd)
        self.mod._lock_release(fd)

    def test_without_fcntl_it_stops_with_an_error_not_busy(self) -> None:
        self.mod.fcntl = None
        code, err = self.acquire_exit()
        self.assertEqual(code, 2)
        self.assertIn("fcntl", err)

    @unittest.skipIf(hasattr(os, "geteuid") and os.geteuid() == 0, "root は書けないファイルも開ける")
    def test_lock_file_that_cannot_be_written_is_still_taken(self) -> None:
        """別のユーザーが作った (例: 一度 sudo で流した)・0444 のロックファイルでも取れる。解放でファイルを消さないので、
        書けないことでエラーにすると、そのファイルが残る限り integrate が止まり続ける。"""
        self.lock.write_text(str(self.dead_pid()), encoding="utf-8")
        self.lock.chmod(0o444)
        self.addCleanup(self.lock.chmod, 0o644)
        fd = self.acquire()
        self.assertFd(fd)
        self.assertIsNone(self.acquire(self.load()))  # 読み取りの fd の flock でも、他の取り手を締め出す
        self.mod._lock_release(fd)
        again = self.acquire(self.load())
        self.assertFd(again)
        self.mod._lock_release(again)

    @unittest.skipIf(hasattr(os, "geteuid") and os.geteuid() == 0, "root は読めないファイルも開ける")
    def test_lock_file_that_cannot_be_read_either_is_an_error_not_busy(self) -> None:
        """読み取りでも開けない (0000)・作れない (置き場に書けない) ときは BUSY ではなくエラー。作れないときは、
        読み取りで開き直した失敗 (ファイルが無い) ではなく、作れなかった理由を出す。"""
        self.lock.write_text("", encoding="utf-8")
        self.lock.chmod(0o000)  # 消すのに要るのは置き場の権限なので、後片付けで戻さなくてよい
        code, err = self.acquire_exit()
        self.assertEqual(code, 2)
        self.assertIn(str(self.lock), err)
        self.lock.unlink()
        self.tools.parent.chmod(0o555)
        self.addCleanup(self.tools.parent.chmod, 0o755)
        code, err = self.acquire_exit()
        self.assertEqual(code, 2)
        self.assertIn(os.strerror(errno.EACCES), err)
        self.assertNotIn(os.strerror(errno.ENOENT), err)

    def test_lock_path_that_cannot_be_opened_is_an_error_not_busy(self) -> None:
        """開けないロックのパスは、BUSY を返し続けずにエラーで止まる。"""
        self.lock.mkdir()
        code, err = self.acquire_exit()
        self.assertEqual(code, 2)
        self.assertIn(str(self.lock), err)

    def test_flock_failure_other_than_busy_is_an_error(self) -> None:
        """他の取り手がいる (BlockingIOError) 以外の失敗は BUSY にしない (次の tick も同じ失敗を繰り返す)。"""
        def flock(fd: int, op: int) -> None:
            raise OSError(errno.ENOLCK, "No locks available")
        self.mod.fcntl = types.SimpleNamespace(flock=flock, LOCK_EX=fcntl.LOCK_EX, LOCK_NB=fcntl.LOCK_NB)
        before = self.open_fds()
        code, err = self.acquire_exit()
        self.assertEqual(code, 2)
        self.assertIn("No locks available", err)
        self.assertEqual(self.open_fds(), before)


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
