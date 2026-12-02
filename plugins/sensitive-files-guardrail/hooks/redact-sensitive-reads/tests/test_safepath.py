"""safepath.classify / open_regular / is_regular_directory / expand_like_cli のテスト。"""
from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

from _testutil import FIXTURES  # noqa: F401

from core.safepath import (
    classify,
    expand_like_cli,
    is_regular_directory,
    normalize,
    open_regular,
)


class TestNormalize(unittest.TestCase):
    # (ラベル = 畳む前のテスト名, path, cwd, 期待する path)
    NORMALIZE_CASES = (
        ("test_relative", "foo.txt", "/tmp", Path("/tmp/foo.txt")),
        ("test_absolute", "/etc/hosts", "/tmp", Path("/etc/hosts")),
        ("test_dotdot", "../other/foo", "/tmp/sub", Path("/tmp/other/foo")),
    )

    def test_normalize(self):
        self.assertTrue(self.NORMALIZE_CASES)
        for case, path, cwd, expected in self.NORMALIZE_CASES:
            with self.subTest(case=case, path=path, cwd=cwd):
                self.assertEqual(normalize(path, cwd), expected)


class TestExpandLikeCli(unittest.TestCase):
    """``expand_like_cli`` は Claude Code が Grep の path にかける展開を写す (0.36.8)。

    CLI 2.1.334 の実測: 前後の空白を落とし、``~`` 単独と ``~/`` 始まりだけを
    ホームに展開する。``~user`` は展開しない。
    """

    HOME = os.path.join(os.sep, "fake-home", "u")

    # (入力, 期待する文字列。None はホームそのもの)
    CASES = (
        ("~", None),
        (" ~ ", None),
        ("~/", None),
        ("~/.ssh/id_rsa", os.path.join(HOME, ".ssh", "id_rsa")),
        ("~//etc/x", os.path.join(HOME, "etc", "x")),
        ("~/a/../b", os.path.join(HOME, "b")),
        (" ~/a b/c.pem\t", os.path.join(HOME, "a b", "c.pem")),
        ("\ufeff.env\u3000", ".env"),
        ("\u00a0/abs/.env\u2028", "/abs/.env"),
        ("~user/x", "~user/x"),
        ("~user", "~user"),
        ("x/~/y", "x/~/y"),
        ("a b", "a b"),
        ("   ", ""),
    )

    def test_expand_like_cli(self):
        from unittest import mock

        self.assertTrue(self.CASES)
        with mock.patch.dict(os.environ, {"HOME": self.HOME, "USERPROFILE": self.HOME}):
            for raw, expected in self.CASES:
                with self.subTest(raw=raw):
                    want = self.HOME if expected is None else expected
                    self.assertEqual(expand_like_cli(raw), want)

    def test_keeps_characters_that_javascript_trim_keeps(self):
        # Python の str.strip() は落とすが JavaScript の trim は落とさない文字。
        # CLI はこれらを残したまま検索する (存在しない名前になる)
        for ch in ("\x1c", "\x1f", "\x85"):
            with self.subTest(ch=hex(ord(ch))):
                self.assertEqual(expand_like_cli(ch + ".env" + ch), ch + ".env" + ch)


class TestExpandLikeCliGitBashDrive(unittest.TestCase):
    """Windows では Git Bash の表記 ``/c/...`` を ``C:\\...`` に読み替える (0.36.11)。

    CLI 2.1.334 の本体 (Grep の path の展開): 前後の空白を落とした後、Windows で
    ``/^\\/[a-z]\\//i`` に当たれば、ドライブ文字を大文字にし、残りの ``/`` を ``\\`` に
    する。macOS / Linux の CLI は読み替えない。文字列だけの変換なので、``windows`` を
    明示すればどの OS でも同じ結果になる。
    """

    # (入力, windows=True の期待)。windows=False では前後の空白を落とすだけ
    TRANSLATED = (
        ("/c/Users/u/.env", "C:\\Users\\u\\.env"),
        ("/C/Users/u/.env", "C:\\Users\\u\\.env"),
        ("/d/x", "D:\\x"),
        ("/z/a/b/", "Z:\\a\\b\\"),
        ("/c/", "C:\\"),
        (" /c/x\t", "C:\\x"),
        ("\ufeff/c/x\u3000", "C:\\x"),
        ("/c/a\\b/.env", "C:\\a\\b\\.env"),
        ("/c//x", "C:\\\\x"),
        ("/c/a/../.env", "C:\\a\\..\\.env"),
    )
    # CLI も読み替えない形 (windows=True でも前後の空白を落とすだけ)
    UNCHANGED = (
        "/c",
        " /c ",
        "/cc/x",
        "/cygdrive/c/x",
        "//c/x",
        "/1/x",
        "/_/x",
        "/\u017f/x",
        "/\u212a/x",
        "/\u00e9/x",
        "c/x",
        "./c/x",
        "x/c/y",
        "\\c\\x",
        "C:\\x",
        "C:/x",
        "/abs/.env",
    )

    def _expand(self, raw: str, windows: bool) -> str:
        # 変異で例外が漏れたら ERROR ではなく FAIL に数える
        try:
            return expand_like_cli(raw, windows=windows)
        except Exception as e:  # noqa: BLE001
            self.fail(f"expand_like_cli raised {type(e).__name__}: {e}")

    def test_git_bash_drive_is_translated_only_on_windows(self):
        self.assertEqual(len(self.TRANSLATED), 10)
        for raw, want in self.TRANSLATED:
            with self.subTest(raw=raw):
                self.assertEqual(self._expand(raw, True), want)
                self.assertEqual(self._expand(raw, False), raw.strip(" \t\ufeff\u3000"))

    def test_forms_the_cli_does_not_translate(self):
        self.assertEqual(len(self.UNCHANGED), 17)
        for raw in self.UNCHANGED:
            for windows in (True, False):
                with self.subTest(raw=raw, windows=windows):
                    self.assertEqual(self._expand(raw, windows), raw.strip(" "))

    def test_platform_default(self):
        # 既定は Windows でだけ読み替える (CLI の ``E()==="windows"`` と同じ)
        self.assertEqual(
            self._expand("/c/x/.env", os.name == "nt"), expand_like_cli("/c/x/.env")
        )
        want = "C:\\x\\.env" if os.name == "nt" else "/c/x/.env"
        self.assertEqual(expand_like_cli("/c/x/.env"), want)


def _home_env(state: str) -> dict[str, str]:
    """``HOME`` を空 (``"empty"``) か未設定 (``"unset"``) にした env。"""
    env = {k: v for k, v in os.environ.items() if k != "HOME"}
    if state == "empty":
        env["HOME"] = ""
    return env


@unittest.skipIf(os.name == "nt", "passwd のホームは POSIX だけ")
class TestExpandLikeCliWithoutHome(unittest.TestCase):
    """``HOME`` が空・未設定のときも、CLI と同じホームに展開する (0.36.8)。

    CLI (Bun の ``os.homedir()``) は ``HOME`` が空でも未設定でも passwd の
    ホームを返す (Bun 1.3.13 実測)。Python の ``expanduser`` は空の ``HOME``
    で ``/`` を返すので、``~/x/.env`` を ``/x/.env`` と読んでいた。passwd も
    引けないときは展開しない (0.36.7 と同じ cwd 相対)。
    """

    PASSWD_HOME = os.path.join(os.sep, "fake-passwd", "u")

    def _expand(self, raw: str) -> str:
        # 変異で例外が漏れたら ERROR ではなく FAIL に数える
        try:
            return expand_like_cli(raw)
        except Exception as e:  # noqa: BLE001
            self.fail(f"expand_like_cli raised {type(e).__name__}: {e}")

    def test_empty_or_unset_home_uses_the_password_entry(self):
        from types import SimpleNamespace
        from unittest import mock

        entry = SimpleNamespace(pw_dir=self.PASSWD_HOME)
        for state in ("empty", "unset"):
            with self.subTest(home=state), mock.patch.dict(
                os.environ, _home_env(state), clear=True
            ), mock.patch("pwd.getpwuid", return_value=entry):
                self.assertEqual(
                    self._expand("~/x/.env"), os.path.join(self.PASSWD_HOME, "x", ".env")
                )
                self.assertEqual(self._expand(" ~ "), self.PASSWD_HOME)

    def test_empty_home_matches_the_real_password_entry(self):
        import pwd
        from unittest import mock

        real = pwd.getpwuid(os.getuid()).pw_dir
        with mock.patch.dict(os.environ, {"HOME": ""}):
            self.assertEqual(self._expand("~/x/.env"), os.path.normpath(os.path.join(real, "x", ".env")))

    def test_undeterminable_home_is_not_expanded(self):
        """passwd も引けない・ホームが空なら ``~`` を cwd 相対のまま残す。

        ``/`` に倒すと、cwd の ``~`` ディレクトリの下で 0.36.7 が止めていた
        ファイルを、空の ``HOME`` だけを理由に allow に変える。
        """
        import sys
        from types import SimpleNamespace
        from unittest import mock

        failures = {
            "KeyError": lambda: mock.patch("pwd.getpwuid", side_effect=KeyError("uid")),
            "ImportError": lambda: mock.patch.dict(sys.modules, {"pwd": None}),
            "empty pw_dir": lambda: mock.patch(
                "pwd.getpwuid", return_value=SimpleNamespace(pw_dir="")
            ),
        }
        for state in ("empty", "unset"):
            for name, patcher in failures.items():
                with self.subTest(home=state, failure=name), mock.patch.dict(
                    os.environ, _home_env(state), clear=True
                ), patcher():
                    self.assertEqual(self._expand("~/x/.env"), "~/x/.env")
                    self.assertEqual(self._expand(" ~ "), "~")


class _BaseTmp(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(self._cleanup)

    def _cleanup(self):
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)


class TestClassify(_BaseTmp):
    def test_regular(self):
        p = Path(self.tmp) / "plain.txt"
        p.write_text("hi")
        self.assertEqual(classify(p), "regular")

    def test_missing(self):
        p = Path(self.tmp) / "nope.txt"
        self.assertEqual(classify(p), "missing")

    def test_symlink(self):
        target = Path(self.tmp) / "target.txt"
        target.write_text("hi")
        link = Path(self.tmp) / "link.txt"
        os.symlink(target, link)
        self.assertEqual(classify(link), "symlink")

    def test_broken_symlink(self):
        link = Path(self.tmp) / "broken.txt"
        os.symlink(Path(self.tmp) / "nonexistent", link)
        self.assertEqual(classify(link), "symlink")

    def test_fifo(self):
        fifo = Path(self.tmp) / "pipe.fifo"
        if not hasattr(os, "mkfifo"):
            self.skipTest("FIFO は POSIX のみ (Windows には名前付きパイプの別体系しか無い)")
        os.mkfifo(fifo)
        self.assertEqual(classify(fifo), "special")

    def test_directory_is_not_special(self):
        """内部バックログ: ディレクトリは S_ISREG でないだけで FIFO/socket/
        device (special) とは別物。専用の分類値を返す。"""
        d = Path(self.tmp) / "subdir"
        d.mkdir()
        self.assertEqual(classify(d), "directory")

    def test_symlink_to_directory_is_symlink_not_directory(self):
        """symlink 判定 (lstat) が S_ISDIR 判定より先に効くこと。"""
        target = Path(self.tmp) / "realdir"
        target.mkdir()
        link = Path(self.tmp) / "linkdir"
        os.symlink(target, link)
        self.assertEqual(classify(link), "symlink")


class TestOpenRegular(_BaseTmp):
    """fd ベースの open_regular。O_NOFOLLOW でうっかり symlink を防ぐ前提
    (0.6.0 で fstat 再確認は撤廃)。"""

    def test_small_file_returns_fd(self):
        p = Path(self.tmp) / "small.txt"
        payload = b"hello world"
        p.write_bytes(payload)
        fd, total = open_regular(p)
        try:
            self.assertIsInstance(fd, int)
            self.assertEqual(total, len(payload))
            # fd から読み出せる
            data = os.read(fd, 64)
            self.assertEqual(data, payload)
        finally:
            os.close(fd)

    def test_large_file_size_reported(self):
        p = Path(self.tmp) / "large.txt"
        payload = b"x" * 5000
        p.write_bytes(payload)
        fd, total = open_regular(p)
        try:
            self.assertEqual(total, 5000)
        finally:
            os.close(fd)


class TestOpenRegularTOCTOU(_BaseTmp):
    """symlink を事前に置くと O_NOFOLLOW で ELOOP (UNIX のみ決定的)。

    FIFO/socket/device は ``classify`` が ``special`` で先に止めるため、
    ``open_regular`` は通常ファイル以外では呼ばれない前提。ここでは symlink 経路
    だけ TOCTOU 緩和を確認する (fifo の直接 open はブロックするため省略)。
    """

    def test_symlink_raises(self):
        if not hasattr(os, "O_NOFOLLOW"):
            self.skipTest("O_NOFOLLOW not available on this platform")
        target = Path(self.tmp) / "target.txt"
        target.write_text("hi")
        link = Path(self.tmp) / "link.txt"
        os.symlink(target, link)
        with self.assertRaises(OSError):
            open_regular(link)


class TestOpenRegularFdOwnership(_BaseTmp):
    """fd の close は with os.fdopen(fd) に委譲されるべき。"""

    def test_fd_closed_after_fdopen_with_exits(self):
        p = Path(self.tmp) / "small.txt"
        p.write_bytes(b"hi")
        fd, _size = open_regular(p)
        with os.fdopen(fd, "rb") as f:
            f.read()
        # with 終了後、fd は閉じられているはず → fstat が失敗する
        with self.assertRaises(OSError):
            os.fstat(fd)


class TestIsRegularDirectory(_BaseTmp):
    """Edit/Write 用の親ディレクトリ判定。Step 6 で使う。"""

    def test_regular_directory(self):
        d = Path(self.tmp) / "subdir"
        d.mkdir()
        self.assertTrue(is_regular_directory(d))

    def test_missing_returns_false(self):
        self.assertFalse(is_regular_directory(Path(self.tmp) / "nope"))

    def test_symlink_to_directory_returns_false(self):
        target = Path(self.tmp) / "real"
        target.mkdir()
        link = Path(self.tmp) / "link"
        os.symlink(target, link)
        self.assertFalse(is_regular_directory(link))

    def test_file_returns_false(self):
        p = Path(self.tmp) / "file.txt"
        p.write_text("x")
        self.assertFalse(is_regular_directory(p))



class TestOpenFlags(unittest.TestCase):
    """``_open_flags`` は Windows で ``O_BINARY`` を立てる (0.34.2)。

    無いと C ランタイムのテキストモードになり、``0x1A`` で読み取りが打ち切られて
    それより後ろの行を redaction が走査しない。macOS / Linux には ``O_BINARY`` が
    無いので属性を注入して検証する。
    """

    def test_o_binary_is_set_when_available(self):
        from unittest import mock

        from core import safepath
        with mock.patch.object(os, "O_BINARY", 0x8000, create=True):
            self.assertTrue(safepath._open_flags() & 0x8000)

    def test_posix_flags_are_unchanged_without_o_binary(self):
        from core import safepath
        if hasattr(os, "O_BINARY"):
            self.skipTest("O_BINARY のある環境")
        self.assertTrue(safepath._open_flags() & os.O_NOFOLLOW)


if __name__ == "__main__":
    unittest.main()
