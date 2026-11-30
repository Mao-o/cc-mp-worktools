"""patterns ファイルは通常のファイルだけを読み、止まらないこと (0.36.6)。

``_shared.patterns._read_patterns_text`` は 0.36.5 まで ``Path.read_text`` で開いていたので、4 つの tier
(既定・repo 同梱・user・旧パス) のどれかが書き手のいない FIFO だと open が書き手を待って戻らなかった。
``load_patterns`` は Read / Edit / Write / Grep / Bash の全呼出と Stop で毎回呼ばれるので、hook が
Claude Code の hook timeout で打ち切られる (打ち切られた hook の出力は捨てられ、ツール呼出は検証されずに
通る)。``/dev/zero`` のようなデバイスは読み終わらず、端末 (tty) は入力を待つ。

0.36.6 からは git の pointer の読み (0.36.5) と同じく ``O_NONBLOCK`` で開き、``fstat`` で通常のファイルと
確かめてから読む。通常のファイルでないもの (FIFO・デバイス・ディレクトリ。``/dev/null`` を含む) は読まずに
``PatternsNotRegularFileError`` (``OSError``) = patterns を読めない扱い: 既定なら呼出元の
``patterns_unavailable``、他の tier なら ``warn_callback`` + その tier を読まない。

止まる退行でも suite 全体を止めないよう、通常のファイルでないものを読む呼出は別プロセスで timeout を付けて
流す。止まったら FAIL (どの入力で止まったかを出す)。例外が抜けたら、その型の名前を返して比べる。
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

from _testutil import _HOOKS_DIR

from _shared import patterns as P

# 別プロセスで case の列を順に load_patterns に通し、1 case ごとに 1 行の JSON を出す (止まったときに
# どこまで返ったかを読めるように、1 行ずつ flush する)。例外は型の名前で返す。
# ``/dev/zero`` を読み続ける退行は止まるのではなくメモリを使い続けるので、見張りの thread が使用量の
# 上限で exit 3 にする (読みの syscall は GIL を離すので見張りが動ける)。
_RUNAWAY_EXIT = 3
_PROBE = """
import json, os, resource, sys, threading, time
sys.path.insert(0, sys.argv[1])
from pathlib import Path
from _shared import patterns as P

def _watch():
    unit = 1 if sys.platform == "darwin" else 1024
    while True:
        time.sleep(0.02)
        if resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * unit > 256 * 1024 * 1024:
            os._exit(%d)

threading.Thread(target=_watch, daemon=True).start()
for case in json.loads(sys.argv[2]):""" % _RUNAWAY_EXIT + """
    os.environ["HOME"] = case["home"]
    os.environ["USERPROFILE"] = case["home"]
    warned, migrated = [], []
    try:
        rules = P.load_patterns(
            Path(case["default"]), warn_callback=warned.append,
            migrate_warn_callback=migrated.append, cwd=case["cwd"],
        )
    except Exception as e:
        out = {"raised": type(e).__name__, "oserror": isinstance(e, OSError)}
    else:
        out = {"rules": [[p, ex] for p, ex in rules], "warned": warned, "migrated": migrated}
    print(json.dumps(out), flush=True)
"""

_PROBE_TIMEOUT = 10

_HAS_FIFO = hasattr(os, "mkfifo")
_HAS_PTY = hasattr(os, "openpty") and hasattr(os, "ttyname")

_TIERS = ("default", "project", "user", "legacy")

# 各 tier の中身 (通常のファイルのとき)。tier ごとに違う rule にして、どの tier が読まれたかを結果で区別する。
_CONTENT = {
    "default": "*.pem\n",
    "project": "!proj.pem\n",
    "user": "!user.pem\n",
    "legacy": "!legacy.pem\n",
}
_RULES = {
    "default": [["*.pem", False]],
    "project": [["proj.pem", True]],
    "user": [["user.pem", True]],
    "legacy": [["legacy.pem", True]],
}


def _is_char_device(path: str) -> bool:
    try:
        return stat.S_ISCHR(os.stat(path).st_mode)
    except OSError:
        return False


class _World:
    """1 つの入力の世界: HOME・repo (``.git`` ディレクトリ)・4 つの tier のファイル。

    旧パス (rename 前) の tier は user tier が無いときだけ読まれるので、``target`` が ``legacy`` の世界では
    user tier を置かない (それ以外の世界では旧パスを置かない)。
    """

    def __init__(self, base: Path, target: str):
        self.home = base / "home"
        self.proj = base / "proj"
        (self.proj / ".git").mkdir(parents=True)
        self.home.mkdir()
        self.paths = {
            "default": base / "patterns.txt",
            "project": self.proj / ".claude" / "sensitive-files-guardrail" / "patterns.txt",
            "user": self.home / ".claude" / "sensitive-files-guardrail" / "patterns.local.txt",
            "legacy": self.home / ".claude" / "sensitive-files-guard" / "patterns.local.txt",
        }
        self.present = [t for t in _TIERS if t != ("user" if target == "legacy" else "legacy")]
        for tier in self.present:
            self.paths[tier].parent.mkdir(parents=True, exist_ok=True)
            self.paths[tier].write_text(_CONTENT[tier], encoding="utf-8")

    def case(self) -> dict:
        return {"home": str(self.home), "default": str(self.paths["default"]), "cwd": str(self.proj)}

    def expected_regular(self) -> dict:
        rules = [r for t in self.present for r in _RULES[t]]
        return {"rules": rules, "warned": [], "migrated": ["legacy_patterns_local_in_use"] if "legacy" in self.present else []}

    def expected_unreadable(self, tier: str) -> dict:
        if tier == "default":
            return {"raised": "PatternsNotRegularFileError", "oserror": True}
        rules = [r for t in self.present if t != tier for r in _RULES[t]]
        return {"rules": rules, "warned": ["PatternsNotRegularFileError"], "migrated": []}


class _ProbeBase(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(lambda: shutil.rmtree(self.tmp, ignore_errors=True))
        self.env = {
            k: v for k, v in os.environ.items()
            if k != "CLAUDE_PROJECT_DIR" and not k.startswith("GIT_")
        }

    def world(self, label: str, target: str) -> _World:
        base = self.tmp / label
        base.mkdir()
        return _World(base, target)

    def probe(self, labels: list[str], cases: list[dict]) -> list[dict]:
        """case を別プロセスで順に流す。止まったら、どの label で止まったかを出して FAIL。"""
        try:
            res = subprocess.run(
                [sys.executable, "-c", _PROBE, str(_HOOKS_DIR), json.dumps(cases)],
                capture_output=True, text=True, timeout=_PROBE_TIMEOUT, env=self.env,
            )
        except subprocess.TimeoutExpired as e:
            done = (e.stdout or b"")
            if isinstance(done, bytes):
                done = done.decode("utf-8", "replace")
            n = len(done.splitlines())
            self.fail(f"{labels[n] if n < len(labels) else labels} で load_patterns が止まった (hook timeout で検証が飛ぶ)")
        if res.returncode == _RUNAWAY_EXIT:
            n = len(res.stdout.splitlines())
            self.fail(f"{labels[n] if n < len(labels) else labels} で load_patterns が読み続けた (メモリの上限)")
        self.assertEqual(res.returncode, 0, res.stderr)
        out = [json.loads(line) for line in res.stdout.splitlines()]
        self.assertEqual(len(out), len(cases), res.stdout)
        return out

    def tty(self) -> str:
        """データの無い端末 (pty の slave) のパス。テストの間は master を開いたままにする。"""
        master, slave = os.openpty()
        self.addCleanup(os.close, master)
        self.addCleanup(os.close, slave)
        return os.ttyname(slave)

    def fifo_with_writer(self, path: Path) -> None:
        """書き手のいる FIFO。書き手 (このプロセスの ``O_RDWR``) は中身を書いたまま開いておく。

        読む側が中身を読む実装に戻ると、中身 (``!fifo.pem``) が rule に載るか、書き手が閉じないので
        読み終わらずに止まる。どちらも FAIL になる。
        """
        os.mkfifo(path)
        fd = os.open(path, os.O_RDWR | os.O_NONBLOCK)
        self.addCleanup(os.close, fd)
        os.write(fd, b"!fifo.pem\n")


@unittest.skipUnless(_HAS_FIFO, "FIFO・symlink・デバイスのパスは POSIX のみ")
class TestNonRegularTierIsUnreadableWithoutWaiting(_ProbeBase):
    """4 tier それぞれに通常のファイルでないものを置く: 止まらず、その tier を読めない扱いにする。

    既定は ``PatternsNotRegularFileError`` (``OSError``) を投げ、他の tier は警告してその tier を読まない
    (他の tier の rule と、旧パスへの fallback の有無は変わらない)。
    """

    def _forms(self) -> dict:
        forms = {
            "fifo": lambda p: os.mkfifo(p),
            "symlink-to-fifo": self._symlink_to_fifo,
            "fifo-with-writer": self.fifo_with_writer,
            "dir": lambda p: p.mkdir(),
        }
        if _is_char_device(os.devnull):
            forms["devnull"] = lambda p: os.symlink(os.devnull, p)
        if _is_char_device("/dev/zero"):
            forms["dev-zero"] = lambda p: os.symlink("/dev/zero", p)
        if _HAS_PTY:
            forms["tty"] = lambda p: os.symlink(self.tty(), p)
        return forms

    def _symlink_to_fifo(self, path: Path) -> None:
        real = path.parent / "real-fifo"
        os.mkfifo(real)
        os.symlink(real, path)

    def _run_tier(self, tier: str) -> None:
        labels, cases, expected, worlds = [], [], [], []
        for form, make in self._forms().items():
            w = self.world(f"{tier}-{form}", tier)
            w.paths[tier].unlink()
            make(w.paths[tier])
            labels.append(f"{tier}:{form}")
            cases.append(w.case())
            expected.append(w.expected_unreadable(tier))
            worlds.append(w)
        got = self.probe(labels, cases)
        self.assertEqual(dict(zip(labels, got)), dict(zip(labels, expected)))

    def test_default_tier(self):
        self._run_tier("default")

    def test_project_tier(self):
        self._run_tier("project")

    def test_user_tier(self):
        self._run_tier("user")

    def test_legacy_tier(self):
        self._run_tier("legacy")

    def test_regular_worlds_are_read_in_the_same_probe(self):
        """対照: 同じ世界の作り方で通常のファイルなら、4 tier とも読む (旧パスは user が無いときだけ)。"""
        labels, cases, expected = [], [], []
        for tier in _TIERS:
            w = self.world(f"regular-{tier}", tier)
            labels.append(f"regular:{tier}")
            cases.append(w.case())
            expected.append(w.expected_regular())
        got = self.probe(labels, cases)
        self.assertEqual(dict(zip(labels, got)), dict(zip(labels, expected)))

    def test_non_regular_user_tier_does_not_fall_back_to_legacy(self):
        """user tier が FIFO でも「無い」とは扱わない: 旧パスに fallback しない (今までの読めない user tier と同じ)。

        ``PatternsNotRegularFileError`` を ``FileNotFoundError`` の仲間にすると、旧パスの古い rule が黙って効く。
        """
        w = self.world("user-fifo-with-legacy", "user")
        w.paths["legacy"].parent.mkdir(parents=True)
        w.paths["legacy"].write_text(_CONTENT["legacy"], encoding="utf-8")
        w.paths["user"].unlink()
        os.mkfifo(w.paths["user"])
        [got] = self.probe(["user-fifo-with-legacy"], [w.case()])
        self.assertEqual(got, w.expected_unreadable("user"))


class TestRegularTierIsReadAsBefore(unittest.TestCase):
    """通常のファイルの読みは ``Path.read_text(encoding="utf-8-sig")`` と同じ (0.36.5 までと同じ結果)。

    空・コメントだけ・大きいもの・CRLF・BOM・symlink 越し・hard link。in-process で流す (止まる形を含まない)。
    """

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: shutil.rmtree(self.tmp, ignore_errors=True))

    def _read(self, path: Path) -> str:
        try:
            return P._read_patterns_text(path)
        except Exception as e:  # noqa: BLE001
            self.fail(f"_read_patterns_text から {type(e).__name__} が抜けた")

    def _write(self, raw: bytes, name: str = "patterns.txt") -> Path:
        path = self.tmp / name
        path.write_bytes(raw)
        return path

    def test_shapes_match_path_read_text(self):
        big = "".join(f"rule-{i}.pem\n" for i in range(150000)).encode("utf-8")
        shapes = {
            "empty": b"",
            "comment-only": b"# just a comment\n",
            "large": big,
            "crlf-and-cr": b"*.pem\r\n!a.pem\rb.pem\n",
            "bom": "﻿秘密.txt\n".encode("utf-8"),
            "ctrl-z": b"*.pem\x1a\n!a.pem\n",
        }
        got, want = {}, {}
        for label, raw in shapes.items():
            path = self._write(raw, f"{label}.txt")
            got[label] = self._read(path)
            want[label] = path.read_text(encoding="utf-8-sig")
        self.assertEqual(got, want)
        self.assertEqual(len(got["large"]), len(big), "大きいファイルを途中で切っている")

    @unittest.skipUnless(_HAS_FIFO, "symlink は POSIX で流す (Windows の symlink は権限が要る)")
    def test_links_to_a_regular_file_are_read(self):
        target = self._write(b"*.pem\n!a.pem\n", "real.txt")
        os.symlink(target, self.tmp / "link")
        os.symlink(self.tmp / "link", self.tmp / "link2")
        os.link(target, self.tmp / "hard")
        self.assertEqual(
            {name: self._read(self.tmp / name) for name in ("link", "link2", "hard")},
            {name: "*.pem\n!a.pem\n" for name in ("link", "link2", "hard")},
        )

    def test_directory_is_unreadable_oserror(self):
        """ディレクトリは OSError (POSIX では開けるので ``PatternsNotRegularFileError``、Windows は開く時点の
        ``PermissionError``)。0.36.5 までも ``IsADirectoryError`` / ``PermissionError`` で読めなかった。"""
        try:
            P._read_patterns_text(self.tmp)
        except OSError as e:
            if os.name == "posix":
                self.assertIsInstance(e, P.PatternsNotRegularFileError)
            self.assertNotIsInstance(e, FileNotFoundError)
        except Exception as e:  # noqa: BLE001
            self.fail(f"OSError ではない {type(e).__name__} が抜けた")
        else:
            self.fail("ディレクトリを読めたことにしている")

    def test_missing_and_dangling_are_file_not_found(self):
        """無いもの (と、行き先の無い symlink) は今までどおり ``FileNotFoundError`` (tier は黙って無い扱い)。"""
        paths = {"missing": self.tmp / "absent"}
        if _HAS_FIFO:
            os.symlink(self.tmp / "absent", self.tmp / "dangling")
            paths["dangling"] = self.tmp / "dangling"
        for label, path in paths.items():
            with self.subTest(label):
                with self.assertRaises(FileNotFoundError):
                    P._read_patterns_text(path)

    def test_not_regular_error_is_an_oserror_but_not_file_not_found(self):
        """呼出元は ``except OSError`` で受け、``FileNotFoundError`` (= 無い) とは区別する契約。"""
        self.assertTrue(issubclass(P.PatternsNotRegularFileError, OSError))
        self.assertFalse(issubclass(P.PatternsNotRegularFileError, FileNotFoundError))

    def test_not_regular_error_name_is_log_safe(self):
        """``warn_callback`` には型の名前が渡る。core.logging の detail 文字種ホワイトリストを通る。"""
        from core.logging import _sanitize_detail
        name = P.PatternsNotRegularFileError.__name__
        self.assertEqual(_sanitize_detail(name), name)

    def test_fstat_failure_is_an_oserror(self):
        """``fstat`` の OSError はそのまま OSError (読めない patterns)。"""
        path = self._write(b"*.pem\n")
        with mock.patch.object(P.os, "fstat", side_effect=OSError("mock")):
            try:
                P._read_patterns_text(path)
            except OSError:
                pass
            except Exception as e:  # noqa: BLE001
                self.fail(f"OSError ではない {type(e).__name__} が抜けた")
            else:
                self.fail("fstat が失敗したのに読めたことにしている")

    @unittest.skipUnless(os.path.isdir("/dev/fd"), "/dev/fd の無い OS")
    def test_fd_is_closed(self):
        """読めた形・読まない形・fstat が失敗した形のどれでも fd を閉じる (hook は 1 回の呼出で 4 tier を読む)。"""
        path = self._write(b"*.pem\n")
        others = [self.tmp]
        if _is_char_device(os.devnull):
            others.append(Path(os.devnull))
        before = len(os.listdir("/dev/fd"))
        for _ in range(20):
            self._read(path)
            for other in others:
                with self.assertRaises(OSError):
                    P._read_patterns_text(other)
            with mock.patch.object(P.os, "fstat", side_effect=OSError("mock")):
                with self.assertRaises(OSError):
                    P._read_patterns_text(path)
        self.assertEqual(len(os.listdir("/dev/fd")), before)


_ENTRY = _HOOKS_DIR / "redact-sensitive-reads" / "__main__.py"


@unittest.skipUnless(_HAS_FIFO, "FIFO は POSIX のみ")
class TestHookReturnsWithFifoPatterns(_ProbeBase):
    """hook を実際に起動しても止まらない (hooks.json の PreToolUse の timeout は 2 秒)。

    既定の patterns が FIFO なら「ガードポリシーが読めない」(Read は ask_or_deny、Bash は deny)。user tier が
    FIFO なら、その tier を読まないだけで他の判定は変わらない (``.env`` の Read は deny)。
    """

    def setUp(self):
        super().setUp()
        self.home = self.tmp / "home"
        self.home.mkdir()
        self.repo = self.tmp / "repo"
        (self.repo / ".git").mkdir(parents=True)
        (self.repo / ".env").write_text("KEY=dummy\n")
        self.plugin_root = self.tmp / "plugin"
        self.default = self.plugin_root / "hooks" / "check-sensitive-files" / "patterns.txt"
        self.default.parent.mkdir(parents=True)
        shutil.copyfile(_HOOKS_DIR / "check-sensitive-files" / "patterns.txt", self.default)
        self.env.update({
            "HOME": str(self.home), "USERPROFILE": str(self.home),
            "SFG_LOG_PATH": str(self.home / "redact-hook.log"),
            "CLAUDE_PLUGIN_ROOT": str(self.plugin_root),
        })

    def _decide(self, tool: str, tool_input: dict) -> tuple[str, str]:
        envelope = {
            "tool_name": tool.capitalize(), "tool_input": tool_input,
            "cwd": str(self.repo), "permission_mode": "default",
        }
        try:
            res = subprocess.run(
                [sys.executable, str(_ENTRY), "--tool", tool],
                input=json.dumps(envelope), capture_output=True, text=True,
                timeout=_PROBE_TIMEOUT, env=self.env,
            )
        except subprocess.TimeoutExpired:
            self.fail(f"{tool} の hook が止まった (hook timeout で検証が飛ぶ)")
        self.assertEqual(res.returncode, 0, res.stderr)
        out = json.loads(res.stdout) if res.stdout.strip() else {}
        hso = out.get("hookSpecificOutput") or {}
        return hso.get("permissionDecision") or "allow", hso.get("permissionDecisionReason") or ""

    def test_regular_default_is_the_control(self):
        """対照: 複製した既定の patterns で ``.env`` を deny する (CLAUDE_PLUGIN_ROOT が効いている)。"""
        self.assertEqual(self._decide("read", {"file_path": str(self.repo / ".env")})[0], "deny")

    def test_fifo_default_is_policy_unavailable(self):
        self.default.unlink()
        os.mkfifo(self.default)
        got = {
            "read": self._decide("read", {"file_path": str(self.repo / "README.md")}),
            "bash": self._decide("bash", {"command": "ls"}),
        }
        self.assertEqual({k: v[0] for k, v in got.items()}, {"read": "ask", "bash": "deny"})
        for tool, (_decision, reason) in got.items():
            self.assertIn("ガードポリシー (patterns.txt) が読み込め", reason, tool)

    def test_fifo_user_tier_keeps_other_tiers(self):
        user = self.home / ".claude" / "sensitive-files-guardrail" / "patterns.local.txt"
        user.parent.mkdir(parents=True)
        os.mkfifo(user)
        self.assertEqual(
            {
                "read-env": self._decide("read", {"file_path": str(self.repo / ".env")})[0],
                "bash-cat-env": self._decide("bash", {"command": "cat .env"})[0],
                "read-readme": self._decide("read", {"file_path": str(self.repo / "README.md")})[0],
            },
            {"read-env": "deny", "bash-cat-env": "deny", "read-readme": "allow"},
        )


if __name__ == "__main__":
    unittest.main()
