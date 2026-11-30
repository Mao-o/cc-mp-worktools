"""ログのファイルと lock が通常のファイルでなくても、ログを書く呼出が止まらないこと (0.36.7)。

``core.logging._append`` は 0.36.6 まで ``LOG_PATH.open("a")`` で開いていたので、ログ (既定の
``~/.claude/logs/redact-hook.log`` か ``SFG_LOG_PATH`` の先) が読み手のいない FIFO だと open が読み手を
待って戻らなかった。ローテーションの lock (``<log>.lock``) も素の ``os.open`` だったので、閾値を超えた
ログの隣の lock が FIFO だと同じく止まった。ログを書く呼出 (Read の deny・Bash の分類など) の hook が
Claude Code の hook timeout で打ち切られ、ツール呼出は検証されずに通っていた。

0.36.7 からはどちらも ``_shared.nonblocking.open_regular_nonblocking`` で待たずに開き、通常のファイル
でなければ使わない: ログは書かずに続け、lock はローテーションを譲る (判定は変えない)。

止まる退行でも suite 全体を止めないよう、通常のファイルでないものに書く呼出は別プロセスで timeout を
付けて流す。止まったら FAIL (どの入力で止まったかを出す)。
"""
from __future__ import annotations

import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from _testutil import _HOOKS_DIR, _PKG_DIR

from core import logging as L

# 別プロセスで case の列を順に流し、1 case ごとに 1 行の JSON を出す (止まったときにどこまで返ったかを
# 読めるように 1 行ずつ flush する)。log_info (即時)・遅延した log_info・log_error の 3 つの書き方を通す。
_PROBE = """
import json, sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
sys.path.insert(0, sys.argv[2])
from core import logging as L

for case in json.loads(sys.argv[3]):
    L.LOG_PATH = Path(case["log"])
    L.MAX_LOG_BYTES = case["max"]
    try:
        L.log_info("classify", "probe_info")
        L.begin_deferred()
        L.log_info("classify", "probe_deferred")
        L.flush_deferred("deny")
        L.log_error("probe_error", "probe_err")
    except Exception as e:
        out = {"raised": type(e).__name__}
    else:
        out = {"raised": None}
    print(json.dumps(out), flush=True)
"""

_PROBE_TIMEOUT = 10
_HAS_FIFO = hasattr(os, "mkfifo")
_HAS_PTY = hasattr(os, "openpty") and hasattr(os, "ttyname")
_PROBE_LINES = ("probe_info", "probe_deferred", "probe_err")


def _is_char_device(path: str) -> bool:
    try:
        return stat.S_ISCHR(os.stat(path).st_mode)
    except OSError:
        return False


class _Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(lambda: shutil.rmtree(self.tmp, ignore_errors=True))
        self.env = {
            k: v for k, v in os.environ.items()
            if k != "CLAUDE_PROJECT_DIR" and not k.startswith("GIT_")
        }

    def probe(self, labels: list[str], cases: list[dict]) -> list[dict]:
        """case を別プロセスで順に流す。止まったら、どの label で止まったかを出して FAIL。"""
        try:
            res = subprocess.run(
                [sys.executable, "-c", _PROBE, str(_HOOKS_DIR), str(_PKG_DIR), json.dumps(cases)],
                capture_output=True, text=True, timeout=_PROBE_TIMEOUT, env=self.env,
            )
        except subprocess.TimeoutExpired as e:
            done = e.stdout or b""
            if isinstance(done, bytes):
                done = done.decode("utf-8", "replace")
            n = len(done.splitlines())
            self.fail(f"{labels[n] if n < len(labels) else labels} でログを書く呼出が止まった (hook timeout で検証が飛ぶ)")
        self.assertEqual(res.returncode, 0, res.stderr)
        out = [json.loads(line) for line in res.stdout.splitlines()]
        self.assertEqual(len(out), len(cases), res.stdout)
        return out

    def fifo(self, path: Path) -> None:
        os.mkfifo(path)

    def symlink_to_fifo(self, path: Path) -> None:
        real = path.parent / f"real-{path.name}"
        os.mkfifo(real)
        os.symlink(real, path)

    def fifo_with_reader(self, path: Path) -> int:
        """読み手のいる FIFO。読み手 (このプロセスの非ブロッキングの fd) を返す。

        書きの open は読み手がいれば開けるので、書く実装に戻ると probe の行がここに届く。
        """
        os.mkfifo(path)
        fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK)
        self.addCleanup(os.close, fd)
        return fd

    def tty(self, path: Path) -> int:
        """データの無い端末 (pty の slave) を指す symlink。master (非ブロッキング) を返す。"""
        master, slave = os.openpty()
        self.addCleanup(os.close, master)
        self.addCleanup(os.close, slave)
        os.set_blocking(master, False)
        os.symlink(os.ttyname(slave), path)
        return master

    def drained(self, fd: int) -> bytes:
        try:
            return os.read(fd, 65536)
        except BlockingIOError:
            return b""


@unittest.skipUnless(_HAS_FIFO, "FIFO・symlink・デバイスのパスは POSIX のみ")
class TestNonRegularLogIsNotWrittenAndDoesNotBlock(_Base):
    """ログ自体が通常のファイルでない: 止まらず、例外も出さず、何も書かない。"""

    def test_forms(self):
        labels, cases, readers = [], [], {}
        forms = {
            "fifo": self.fifo,
            "symlink-to-fifo": self.symlink_to_fifo,
            "fifo-with-reader": lambda p: readers.__setitem__("fifo-with-reader", self.fifo_with_reader(p)),
            "dir": lambda p: p.mkdir(),
        }
        if _is_char_device(os.devnull):
            forms["devnull"] = lambda p: os.symlink(os.devnull, p)
        if _HAS_PTY:
            forms["tty"] = lambda p: readers.__setitem__("tty", self.tty(p))
        for form, make in forms.items():
            path = self.tmp / f"{form}.log"
            make(path)
            labels.append(form)
            cases.append({"log": str(path), "max": 5 * 1024 * 1024})
        got = self.probe(labels, cases)
        self.assertEqual(dict(zip(labels, got)), {label: {"raised": None} for label in labels})
        self.assertEqual(
            {form: self.drained(fd) for form, fd in readers.items()},
            {form: b"" for form in readers},
            "通常のファイルでないログに書いている",
        )

    def test_regular_log_is_the_control(self):
        """対照: 同じ probe で、通常のファイルなら 3 つの書き方の行がすべて追記される。"""
        path = self.tmp / "regular.log"
        path.write_text("EXISTING\n", encoding="utf-8")
        [got] = self.probe(["regular"], [{"log": str(path), "max": 5 * 1024 * 1024}])
        self.assertEqual(got, {"raised": None})
        body = path.read_text(encoding="utf-8")
        self.assertTrue(body.startswith("EXISTING\n"), body)
        for marker in _PROBE_LINES:
            self.assertIn(marker, body)

    def test_links_to_a_regular_log_are_written(self):
        """対照: 通常のファイルを指す symlink のログは、指す先へ追記する (symlink は置き換えない)。"""
        real = self.tmp / "real.log"
        real.write_text("EXISTING\n", encoding="utf-8")
        link = self.tmp / "link.log"
        os.symlink(real, link)
        [got] = self.probe(["symlink-to-regular"], [{"log": str(link), "max": 5 * 1024 * 1024}])
        self.assertEqual(got, {"raised": None})
        self.assertTrue(os.path.islink(link), "symlink を置き換えた")
        body = real.read_text(encoding="utf-8")
        self.assertTrue(body.startswith("EXISTING\n"), body)
        for marker in _PROBE_LINES:
            self.assertIn(marker, body)


@unittest.skipUnless(_HAS_FIFO and L.fcntl is not None, "FIFO は POSIX のみ。fcntl の無い OS はローテーションしない")
class TestNonRegularRotationLockDoesNotBlock(_Base):
    """閾値を超えたログの隣の lock が通常のファイルでない: 止まらず、ローテーションを譲り、追記は続く。"""

    def _over_threshold_log(self, name: str) -> Path:
        path = self.tmp / name / "redact-hook.log"
        path.parent.mkdir()
        path.write_text("OLD_GENERATION\n" * 40, encoding="utf-8")
        return path

    def test_forms(self):
        labels, cases, logs, readers = [], [], {}, {}
        forms = {
            "fifo": self.fifo,
            "symlink-to-fifo": self.symlink_to_fifo,
            "fifo-with-reader": lambda p: readers.__setitem__("fifo-with-reader", self.fifo_with_reader(p)),
            "dir": lambda p: p.mkdir(),
        }
        if _is_char_device(os.devnull):
            forms["devnull"] = lambda p: os.symlink(os.devnull, p)
        for form, make in forms.items():
            log = self._over_threshold_log(form)
            make(Path(str(log) + ".lock"))
            labels.append(form)
            cases.append({"log": str(log), "max": 200})
            logs[form] = log
        got = self.probe(labels, cases)
        self.assertEqual(dict(zip(labels, got)), {label: {"raised": None} for label in labels})
        for form, log in logs.items():
            with self.subTest(form):
                self.assertFalse(Path(str(log) + ".1").exists(), "通常のファイルでない lock でローテーションした")
                body = log.read_text(encoding="utf-8")
                self.assertTrue(body.startswith("OLD_GENERATION\n"), body[:80])
                for marker in _PROBE_LINES:
                    self.assertIn(marker, body)
        self.assertEqual(
            {form: self.drained(fd) for form, fd in readers.items()},
            {form: b"" for form in readers},
        )

    def test_regular_lock_is_the_control(self):
        """対照: lock が無ければ作って回す (同じ probe・同じ閾値で ``.1`` ができる)。"""
        log = self._over_threshold_log("regular")
        [got] = self.probe(["regular"], [{"log": str(log), "max": 200}])
        self.assertEqual(got, {"raised": None})
        rotated = Path(str(log) + ".1")
        self.assertTrue(rotated.is_file(), "通常のファイルの lock でローテーションしていない")
        self.assertIn("OLD_GENERATION", rotated.read_text(encoding="utf-8"))
        self.assertTrue(Path(str(log) + ".lock").is_file())

    def test_link_to_a_regular_lock_still_rotates(self):
        """対照: 通常のファイルを指す symlink の lock でも、lock を取って回す。"""
        log = self._over_threshold_log("lock-symlink")
        real_lock = log.parent / "real.lock"
        real_lock.write_bytes(b"")
        os.symlink(real_lock, str(log) + ".lock")
        [got] = self.probe(["symlink-to-regular"], [{"log": str(log), "max": 200}])
        self.assertEqual(got, {"raised": None})
        self.assertTrue(Path(str(log) + ".1").is_file(), "通常のファイルを指す lock でローテーションしていない")


@unittest.skipUnless(os.name == "posix", "permission bits は POSIX で比べる")
class TestCreatedFilesKeepTheirPermissions(unittest.TestCase):
    """作るときの permission は 0.36.6 と同じ: ログは ``open()`` の既定 (0o666 に umask)、lock は 0o600。"""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: shutil.rmtree(self.tmp, ignore_errors=True))
        old = os.umask(0o022)
        self.addCleanup(os.umask, old)

    def _mode(self, path: Path) -> int:
        return stat.S_IMODE(os.stat(path).st_mode)

    def test_log_is_created_like_open_append(self):
        log = self.tmp / "new.log"
        with mock.patch.object(L, "LOG_PATH", log):
            L.log_info("classify", "first")
        self.assertTrue(log.is_file(), "無いログを作っていない")
        self.assertEqual(self._mode(log), 0o644)
        self.assertIn("first", log.read_text(encoding="utf-8"))

    @unittest.skipIf(L.fcntl is None, "fcntl の無い OS は lock を作らない")
    def test_lock_is_created_private(self):
        log = self.tmp / "big.log"
        log.write_text("X" * 1000, encoding="utf-8")
        with mock.patch.object(L, "LOG_PATH", log), mock.patch.object(L, "MAX_LOG_BYTES", 200):
            L.log_info("classify", "rotated")
        lock = Path(str(log) + ".lock")
        self.assertTrue(lock.is_file(), "lock を作っていない")
        self.assertEqual(self._mode(lock), 0o600)
        self.assertTrue(Path(str(log) + ".1").exists())


_ENTRY = _HOOKS_DIR / "redact-sensitive-reads" / "__main__.py"


@unittest.skipUnless(_HAS_FIFO, "FIFO は POSIX のみ")
class TestHookReturnsWithFifoLog(_Base):
    """hook を実際に起動しても止まらない (hooks.json の PreToolUse の timeout は 2 秒)。

    ログを書く呼出 (Read の deny・Bash の分類) も、書かない呼出 (Read の allow) も、通常のファイルの
    ログのときと同じ判定を返す。
    """

    _CALLS = {
        "read-env": ("read", {"file_path": "{repo}/.env"}),
        "read-readme": ("read", {"file_path": "{repo}/README.md"}),
        "bash-ls": ("bash", {"command": "ls"}),
        "bash-cat-env": ("bash", {"command": "cat .env"}),
    }

    def setUp(self):
        super().setUp()
        self.home = self.tmp / "home"
        self.home.mkdir()
        self.repo = self.tmp / "repo"
        (self.repo / ".git").mkdir(parents=True)
        (self.repo / ".env").write_text("KEY=dummy\n")
        (self.repo / "README.md").write_text("# readme\n")
        self.env.pop("CLAUDE_PLUGIN_ROOT", None)
        self.env.update({"HOME": str(self.home), "USERPROFILE": str(self.home)})

    def _decide(self, label: str, log: Path) -> str:
        tool, tool_input = self._CALLS[label]
        envelope = {
            "tool_name": tool.capitalize(),
            "tool_input": {k: v.format(repo=self.repo) for k, v in tool_input.items()},
            "cwd": str(self.repo), "permission_mode": "default",
        }
        try:
            res = subprocess.run(
                [sys.executable, str(_ENTRY), "--tool", tool],
                input=json.dumps(envelope), capture_output=True, text=True,
                timeout=_PROBE_TIMEOUT, env={**self.env, "SFG_LOG_PATH": str(log)},
            )
        except subprocess.TimeoutExpired:
            self.fail(f"{label} の hook が止まった (hook timeout で検証が飛ぶ)")
        self.assertEqual(res.returncode, 0, res.stderr)
        out = json.loads(res.stdout) if res.stdout.strip() else {}
        return (out.get("hookSpecificOutput") or {}).get("permissionDecision") or "allow"

    def test_fifo_log_gives_the_same_decisions_as_a_regular_log(self):
        regular = self.tmp / "regular.log"
        fifo = self.tmp / "fifo.log"
        os.mkfifo(fifo)
        want = {label: self._decide(label, regular) for label in self._CALLS}
        self.assertEqual(
            want,
            {"read-env": "deny", "read-readme": "allow", "bash-ls": "allow", "bash-cat-env": "deny"},
        )
        self.assertTrue(regular.is_file(), "対照のログを作っていない")
        self.assertIn("bash_classify", regular.read_text(encoding="utf-8"), "対照のログに書いていない")
        self.assertEqual({label: self._decide(label, fifo) for label in self._CALLS}, want)
        self.assertTrue(stat.S_ISFIFO(os.lstat(fifo).st_mode), "FIFO を置き換えた")


if __name__ == "__main__":
    unittest.main()
