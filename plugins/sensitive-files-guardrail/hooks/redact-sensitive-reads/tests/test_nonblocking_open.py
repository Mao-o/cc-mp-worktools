"""``_shared.nonblocking`` (0.36.7) の単体テスト: 返す fd・例外の型・失敗したときの fd の後始末。

通常のファイルでないものを開いたときに止まらないことは、使う側のテスト (patterns:
``test_patterns_nonblocking.py`` / git の pointer: ``test_git_pointer_nonblocking.py`` / ログ:
``test_log_nonblocking.py`` / stop-ack: Stop 側の ``test_fifo_stop_ack.py``) が別プロセスで固定する。
ここは止まる形を含まないので in-process で流す。
"""
from __future__ import annotations

import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from _testutil import FIXTURES  # noqa: F401

from _shared import nonblocking as N
from core import logging as L

_HAS_DEV_FD = os.path.isdir("/dev/fd")


class TestOpenRegularNonblocking(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: shutil.rmtree(self.tmp, ignore_errors=True))

    def test_regular_file_fd_reads_and_writes(self):
        path = self.tmp / "a.txt"
        fd = N.open_regular_nonblocking(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND)
        try:
            os.write(fd, b"one\n")
        finally:
            os.close(fd)
        fd = N.open_regular_nonblocking(path, os.O_RDONLY)
        try:
            self.assertEqual(os.read(fd, 100), b"one\n")
        finally:
            os.close(fd)

    def test_missing_is_file_not_found(self):
        with self.assertRaises(FileNotFoundError):
            N.open_regular_nonblocking(self.tmp / "absent", os.O_RDONLY)

    def test_not_regular_error_is_an_oserror_but_not_file_not_found(self):
        """呼出元は ``except OSError`` で受け、「無い」(``FileNotFoundError``) とは区別する契約。"""
        self.assertTrue(issubclass(N.NotRegularFileError, OSError))
        self.assertFalse(issubclass(N.NotRegularFileError, FileNotFoundError))

    def test_not_regular_error_name_is_log_safe(self):
        """stop-ack の warning (``load:<型の名前>``) とログの detail の文字種ホワイトリストを通る。"""
        name = N.NotRegularFileError.__name__
        self.assertEqual(L._sanitize_detail(f"load:{name}"), f"load:{name}")

    @unittest.skipUnless(os.name == "posix", "ディレクトリを O_RDONLY で開けるのは POSIX")
    def test_directory_is_not_regular(self):
        with self.assertRaises(N.NotRegularFileError):
            N.open_regular_nonblocking(self.tmp, os.O_RDONLY)

    @unittest.skipUnless(_HAS_DEV_FD, "/dev/fd の無い OS")
    def test_read_regular_text_closes_the_fd_when_the_wrapper_fails(self):
        """fd を開いた後にテキストの wrapper が作れなくても fd を閉じる (hook は 1 回の呼出で何度も読む)。"""
        path = self.tmp / "a.txt"
        path.write_text("x\n", encoding="utf-8")
        before = len(os.listdir("/dev/fd"))
        for _ in range(20):
            with self.assertRaises(LookupError):
                N.read_regular_text(path, "no-such-encoding")
        self.assertEqual(len(os.listdir("/dev/fd")), before)


@unittest.skipUnless(_HAS_DEV_FD, "/dev/fd の無い OS")
class TestLogAppendClosesTheFd(unittest.TestCase):
    """ログの追記で fd を開いた後に wrapper が作れなくても、fd を閉じて黙って続ける。"""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: shutil.rmtree(self.tmp, ignore_errors=True))

    def test_wrapper_failure(self):
        log = self.tmp / "hook.log"
        before = len(os.listdir("/dev/fd"))
        with mock.patch.object(L, "LOG_PATH", log), \
                mock.patch.object(L.os, "fdopen", side_effect=OSError("mock")) as fdopen:
            for _ in range(20):
                L.log_info("classify", "x")
        self.assertEqual(fdopen.call_count, 20, "追記が os.fdopen を通っていない (注入が空振り)")
        self.assertEqual(len(os.listdir("/dev/fd")), before)


if __name__ == "__main__":
    unittest.main()
