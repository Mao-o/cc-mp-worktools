"""stop-ack の state と一時ファイルが通常のファイルでなくても、Stop hook が止まらずに block を返す (0.36.7)。

``stop_ack.load_acked`` は 0.36.6 まで ``Path.read_text`` で開いていたので、自分の session の state
(``~/.claude/sensitive-files-guardrail/stop-ack/<session_id>``) が書き手のいない FIFO だと open が書き手を
待って戻らず、Stop hook が hook timeout (15 秒) で打ち切られて block が届かなかった。``save_acked`` の一時
ファイル (``.<session_id>.tmp``) も ``Path.write_text`` だったので、読み手のいない FIFO だと block を送出
した後に止まった (打ち切られた hook の出力は捨てられるので、送出した block も届かない)。

0.36.7 からは ``_shared.nonblocking`` で待たずに開き、通常のファイルでないものは使わない: 読めない state は
「記録が無い」(block する側)、書けない一時ファイルは「保存できない」(次回も block する側)。

止まる退行でも suite を止めないよう、通常のファイルでないものを読み書きする呼出は別プロセスで timeout を
付けて流す。
"""
from __future__ import annotations

import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from _testutil import _HOOKS_DIR, _PKG_DIR, HermeticGitTestCase
from _testutil import init_repo as _init_repo

import stop_ack

_ENTRY_PATH = _PKG_DIR / "__main__.py"
_TIMEOUT = 10
_HAS_FIFO = hasattr(os, "mkfifo")
_HAS_PTY = hasattr(os, "openpty") and hasattr(os, "ttyname")
_DIGEST = "f" * 64
_SID = "sess-1"

# 別プロセスで case の列を順に stop_ack に通し、1 case ごとに 1 行の JSON を出す (止まったときにどこまで
# 返ったかを読めるように 1 行ずつ flush する)。
_PROBE = """
import json, os, sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
sys.path.insert(0, sys.argv[2])
import stop_ack

for case in json.loads(sys.argv[3]):
    if "home" in case:
        os.environ["HOME"] = case["home"]
        os.environ["USERPROFILE"] = case["home"]
    warned = []
    try:
        if case["op"] == "load":
            out = {"acked": sorted(stop_ack.load_acked(case["sid"], warn=warned.append))}
        elif case["op"] == "save":
            stop_ack.save_acked(case["sid"], set(case["digests"]), warn=warned.append)
            out = {}
        else:
            out = {"looks": stop_ack._looks_like_state_file(Path(case["path"]))}
    except Exception as e:
        out = {"raised": type(e).__name__}
    out["warned"] = warned
    print(json.dumps(out), flush=True)
"""


def _is_char_device(path: str) -> bool:
    try:
        return stat.S_ISCHR(os.stat(path).st_mode)
    except OSError:
        return False


class _Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(lambda: shutil.rmtree(self.tmp, ignore_errors=True))
        self.env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}

    def home(self, label: str) -> Path:
        home = self.tmp / label
        (home / ".claude" / "sensitive-files-guardrail" / "stop-ack").mkdir(parents=True)
        return home

    @staticmethod
    def state_dir(home: Path) -> Path:
        return home / ".claude" / "sensitive-files-guardrail" / "stop-ack"

    def probe(self, labels: list[str], cases: list[dict]) -> list[dict]:
        """case を別プロセスで順に流す。止まったら、どの label で止まったかを出して FAIL。"""
        try:
            res = subprocess.run(
                [sys.executable, "-c", _PROBE, str(_HOOKS_DIR), str(_PKG_DIR), json.dumps(cases)],
                capture_output=True, text=True, timeout=_TIMEOUT, env=self.env,
            )
        except subprocess.TimeoutExpired as e:
            done = e.stdout or b""
            if isinstance(done, bytes):
                done = done.decode("utf-8", "replace")
            n = len(done.splitlines())
            self.fail(f"{labels[n] if n < len(labels) else labels} で stop_ack が止まった (Stop の block が届かない)")
        self.assertEqual(res.returncode, 0, res.stderr)
        out = [json.loads(line) for line in res.stdout.splitlines()]
        self.assertEqual(len(out), len(cases), res.stdout)
        return out

    def symlink_to_fifo(self, path: Path) -> None:
        real = path.parent / f"real-fifo-{path.name}"
        os.mkfifo(real)
        os.symlink(real, path)

    def fifo_with_writer(self, path: Path) -> None:
        """書き手のいる FIFO (中身は報告済みの digest)。書き手はテストの間開いたままにする。

        読む実装に戻ると、書き手が閉じないので読み終わらずに止まる。
        """
        os.mkfifo(path)
        fd = os.open(path, os.O_RDWR | os.O_NONBLOCK)
        self.addCleanup(os.close, fd)
        os.write(fd, f"{_DIGEST}\n".encode("ascii"))

    def fifo_with_reader(self, path: Path) -> int:
        os.mkfifo(path)
        fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK)
        self.addCleanup(os.close, fd)
        return fd

    def tty(self, path: Path) -> None:
        master, slave = os.openpty()
        self.addCleanup(os.close, master)
        self.addCleanup(os.close, slave)
        os.symlink(os.ttyname(slave), path)

    def read_forms(self) -> dict:
        forms = {
            "fifo": os.mkfifo,
            "symlink-to-fifo": self.symlink_to_fifo,
            "fifo-with-writer": self.fifo_with_writer,
            "dir": lambda p: p.mkdir(),
        }
        if _is_char_device(os.devnull):
            forms["devnull"] = lambda p: os.symlink(os.devnull, p)
        if _HAS_PTY:
            forms["tty"] = self.tty
        return forms


@unittest.skipUnless(_HAS_FIFO, "FIFO・symlink・デバイスのパスは POSIX のみ")
class TestNonRegularStateIsNoRecord(_Base):
    """自分の session の state が通常のファイルでない: 止まらず、記録が無い扱い (block する側) で警告する。"""

    def test_load_forms(self):
        labels, cases = [], []
        for form, make in self.read_forms().items():
            home = self.home(f"load-{form}")
            make(self.state_dir(home) / _SID)
            labels.append(form)
            cases.append({"op": "load", "home": str(home), "sid": _SID})
        got = self.probe(labels, cases)
        self.assertEqual(
            dict(zip(labels, got)),
            {label: {"acked": [], "warned": ["load:NotRegularFileError"]} for label in labels},
        )

    def test_regular_state_is_the_control(self):
        """対照: 同じ probe で、通常のファイルの state は読む。別の session の state が FIFO でも関係ない。"""
        home = self.home("load-regular")
        (self.state_dir(home) / _SID).write_text(f"{_DIGEST}\n", encoding="utf-8")
        os.mkfifo(self.state_dir(home) / "other-session")
        [got] = self.probe(["regular"], [{"op": "load", "home": str(home), "sid": _SID}])
        self.assertEqual(got, {"acked": [_DIGEST], "warned": []})

    def test_link_to_a_regular_state_is_read(self):
        """対照: 通常のファイルを指す symlink の state は読む (CHANGELOG の「今までどおり使う」)。"""
        home = self.home("load-symlink-regular")
        real = self.tmp / "real-state"
        real.write_text(f"{_DIGEST}\n", encoding="utf-8")
        os.symlink(real, self.state_dir(home) / _SID)
        [got] = self.probe(["symlink-to-regular"], [{"op": "load", "home": str(home), "sid": _SID}])
        self.assertEqual(got, {"acked": [_DIGEST], "warned": []})

    def test_gc_shape_check_does_not_read_non_regular_files(self):
        """GC の「自分が書いた形か」の読みも止まらず、通常のファイルでないものは形でない (消さない) 扱い。

        呼出元の ``_gc_stale`` は先に ``is_file()`` で絞るので、ここは絞った後に差し替わった場合の守り。
        """
        labels, cases = [], []
        for form, make in self.read_forms().items():
            path = self.tmp / f"looks-{form}"
            make(path)
            labels.append(form)
            cases.append({"op": "looks", "path": str(path)})
        regular = self.tmp / "looks-regular"
        regular.write_text(f"{_DIGEST}\n", encoding="utf-8")
        labels.append("regular")
        cases.append({"op": "looks", "path": str(regular)})
        got = self.probe(labels, cases)
        self.assertEqual(
            dict(zip(labels, got)),
            {label: {"looks": label == "regular", "warned": []} for label in labels},
        )


@unittest.skipUnless(_HAS_FIFO, "FIFO・symlink・デバイスのパスは POSIX のみ")
class TestNonRegularTmpIsNotWritten(_Base):
    """一時ファイルのパスが通常のファイルでない: 止まらず、書かずに保存の失敗として警告する。"""

    def test_save_forms(self):
        labels, cases, homes, readers = [], [], {}, {}
        forms = {
            "fifo": (os.mkfifo, "save:OSError"),
            "symlink-to-fifo": (self.symlink_to_fifo, "save:OSError"),
            "fifo-with-reader": (
                lambda p: readers.__setitem__("fifo-with-reader", self.fifo_with_reader(p)),
                "save:NotRegularFileError",
            ),
            "dir": (lambda p: p.mkdir(), "save:IsADirectoryError"),
        }
        if _is_char_device(os.devnull):
            forms["devnull"] = (lambda p: os.symlink(os.devnull, p), "save:NotRegularFileError")
        expected = {}
        for form, (make, warn) in forms.items():
            home = self.home(f"save-{form}")
            make(self.state_dir(home) / f".{_SID}.tmp")
            labels.append(form)
            cases.append({"op": "save", "home": str(home), "sid": _SID, "digests": [_DIGEST]})
            homes[form] = home
            expected[form] = {"warned": [warn]}
        got = self.probe(labels, cases)
        self.assertEqual(dict(zip(labels, got)), expected)
        for form, home in homes.items():
            with self.subTest(form):
                self.assertFalse(
                    os.path.lexists(self.state_dir(home) / _SID), "書けない一時ファイルから state を作った"
                )
        for form, fd in readers.items():
            try:
                data = os.read(fd, 65536)
            except BlockingIOError:
                data = b""
            self.assertEqual(data, b"", f"{form}: 通常のファイルでない一時ファイルに書いている")

    def test_regular_save_is_the_control(self):
        """対照: 一時ファイルが無ければ書いて state に置き換え、古い state (FIFO を除く) を GC する。"""
        home = self.home("save-regular")
        stamp = time.time() - 8 * 24 * 60 * 60
        stale = self.state_dir(home) / "old-session"
        stale.write_text(f"{_DIGEST}\n", encoding="utf-8")
        os.utime(stale, (stamp, stamp))
        stale_fifo = self.state_dir(home) / "old-fifo"
        os.mkfifo(stale_fifo)
        os.utime(stale_fifo, (stamp, stamp))
        [got] = self.probe(
            ["regular"], [{"op": "save", "home": str(home), "sid": _SID, "digests": [_DIGEST]}]
        )
        self.assertEqual(got, {"warned": []})
        self.assertEqual((self.state_dir(home) / _SID).read_text(encoding="utf-8"), f"{_DIGEST}\n")
        self.assertFalse(stale.exists())
        self.assertTrue(stat.S_ISFIFO(os.lstat(stale_fifo).st_mode), "GC が FIFO を消した")


class TestSaveWritesLikeWriteText(unittest.TestCase):
    """通常のファイルへの書きは 0.36.6 の ``Path.write_text`` と同じ (in-process。止まる形を含まない)。"""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: shutil.rmtree(self.tmp, ignore_errors=True))
        patcher = mock.patch.dict(os.environ, {"HOME": str(self.tmp), "USERPROFILE": str(self.tmp)})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.state_dir = stop_ack.resolve_state_dir()
        self.state_dir.mkdir(parents=True)

    def test_leftover_tmp_is_truncated(self):
        """前回の途中で残った長い一時ファイルがあっても、state は今回の中身だけになる。"""
        (self.state_dir / f".{_SID}.tmp").write_text("x" * 500 + "\n", encoding="utf-8")
        warned: list[str] = []
        stop_ack.save_acked(_SID, {_DIGEST}, warn=warned.append)
        self.assertEqual(warned, [])
        self.assertEqual((self.state_dir / _SID).read_text(encoding="utf-8"), f"{_DIGEST}\n")

    @unittest.skipUnless(os.path.isdir("/dev/fd"), "/dev/fd の無い OS")
    def test_wrapper_failure_closes_the_fd(self):
        """fd を開いた後に wrapper が作れなくても fd を閉じ、保存の失敗として警告する。"""
        before = len(os.listdir("/dev/fd"))
        warned: list[str] = []
        with mock.patch.object(stop_ack.os, "fdopen", side_effect=OSError("mock")):
            for _ in range(20):
                stop_ack.save_acked(_SID, {_DIGEST}, warn=warned.append)
        self.assertEqual(warned, ["save:OSError"] * 20)
        self.assertEqual(len(os.listdir("/dev/fd")), before)
        self.assertFalse((self.state_dir / _SID).exists())


@unittest.skipUnless(_HAS_FIFO, "FIFO は POSIX のみ")
class TestStopHookWithFifoStopAck(HermeticGitTestCase):
    """Stop hook を実際に起動しても止まらない (hooks.json の Stop の timeout は 15 秒)。"""

    def setUp(self):
        super().setUp()
        self.tmp = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(lambda: shutil.rmtree(self.tmp, ignore_errors=True))
        self.home = self.tmp / "home"
        self.state_dir = self.home / ".claude" / "sensitive-files-guardrail" / "stop-ack"
        self.state_dir.mkdir(parents=True)
        self.repo = self.tmp / "repo"
        self.repo.mkdir()
        _init_repo(str(self.repo))
        (self.repo / ".env").write_text("KEY=v\n")

    def _run(self) -> tuple[str, str]:
        """``(stdout, stderr)``。止まったら FAIL。"""
        env = {k: v for k, v in os.environ.items() if k != "CLAUDE_PROJECT_DIR"}
        env.update({
            "HOME": str(self.home), "USERPROFILE": str(self.home),
            "XDG_CONFIG_HOME": str(self.home / ".config"),
        })
        envelope = {"cwd": str(self.repo), "session_id": _SID, "stop_hook_active": False}
        try:
            proc = subprocess.run(
                [sys.executable, str(_ENTRY_PATH)],
                input=json.dumps(envelope).encode("utf-8"),
                capture_output=True, env=env, timeout=_TIMEOUT,
            )
        except subprocess.TimeoutExpired:
            self.fail("stop-ack の FIFO で Stop hook が止まった (hook timeout で block が届かない)")
        err = proc.stderr.decode("utf-8", "replace")
        self.assertEqual(proc.returncode, 0, msg=err)
        return proc.stdout.decode("utf-8"), err

    def _assert_block(self, out: str, err: str) -> None:
        self.assertTrue(out, msg=f"stdout が空 = block が届いていない: {err}")
        payload = json.loads(out)
        self.assertEqual(payload.get("decision"), "block", msg=out)
        self.assertIn(".env", payload.get("reason", ""))

    def test_regular_state_is_the_control(self):
        """対照: 1 回目は block して state を書き、同じ session の 2 回目は報告済みなので黙る。"""
        out, err = self._run()
        self._assert_block(out, err)
        self.assertNotIn("stop_ack_unavailable", err)
        self.assertEqual(self._run(), ("", ""))

    def test_fifo_state_blocks_as_if_unrecorded(self):
        os.mkfifo(self.state_dir / _SID)
        out, err = self._run()
        self._assert_block(out, err)
        self.assertIn("stop_ack_unavailable: load:NotRegularFileError", err)

    def test_fifo_tmp_still_returns_the_block(self):
        os.mkfifo(self.state_dir / f".{_SID}.tmp")
        out, err = self._run()
        self._assert_block(out, err)
        self.assertIn("stop_ack_unavailable: save:OSError", err)


if __name__ == "__main__":
    unittest.main()
