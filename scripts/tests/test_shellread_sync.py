"""scripts/sync_shellread.py と scripts/check_shellread_sync.py (正本をコピーへ配る・一致を確かめる)。"""
from __future__ import annotations

import contextlib
import io
import os
import shutil
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.dirname(HERE)
if SCRIPTS not in sys.path:
    sys.path.insert(0, SCRIPTS)
import check_shellread_sync  # noqa: E402
import sync_shellread  # noqa: E402


def write(path, data: bytes):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(data)


def run(fn, *args):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        rc = fn(*args)
    return rc, out.getvalue(), err.getvalue()


class SyncAndCheck(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = os.path.realpath(tmp.name)
        self.canon = os.path.join(self.root, "shared", "shellread", "shellread")
        write(os.path.join(self.canon, "__init__.py"), b"from ._a import x\n")
        write(os.path.join(self.canon, "_a.py"), "x = 'あ'\r\n".encode("utf-8"))
        write(os.path.join(self.canon, "__pycache__", "_a.cpython-312.pyc"), b"\x00")
        # 正本の隣にあるテストや道具は配らない
        write(os.path.join(self.root, "shared", "shellread", "tests", "test_x.py"), b"")
        self.hook = os.path.join(self.root, "plugins", "p1", "hooks", "h1")
        os.makedirs(self.hook)
        self.copy = os.path.join(self.hook, "_vendor", "shellread")

    def sync(self, *argv):
        return run(sync_shellread.main, list(argv), self.root)

    def check(self):
        return run(check_shellread_sync.main, self.root)

    def test_no_copies_yet(self):
        rc, out, _ = self.check()
        self.assertEqual(rc, 0)
        self.assertIn("コピー 0 個", out)
        rc, out, _ = self.sync()
        self.assertEqual(rc, 0)
        self.assertIn("まだ無い", out)
        self.assertFalse(os.path.exists(self.copy))

    def test_add_makes_a_byte_identical_copy(self):
        rc, out, _ = self.sync("--add", "plugins/p1/hooks/h1")
        self.assertEqual(rc, 0, out)
        self.assertEqual(sorted(os.listdir(self.copy)), ["__init__.py", "_a.py"])
        with open(os.path.join(self.copy, "_a.py"), "rb") as f:
            self.assertEqual(f.read(), "x = 'あ'\r\n".encode("utf-8"))
        self.assertTrue(os.path.exists(os.path.join(self.hook, "_vendor", "__init__.py")))
        self.assertEqual(self.check()[0], 0)

    def test_add_accepts_only_a_hook_directory(self):
        os.makedirs(os.path.join(self.root, "plugins", "p1", "skills", "s"))
        for bad in ("plugins/p1", "plugins/p1/skills/s", "plugins/p1/hooks/missing", "shared/shellread", ".."):
            rc, _, err = self.sync("--add", bad)
            self.assertEqual(rc, 1, bad)
            self.assertIn("hook のディレクトリではない", err)

    def test_unknown_arguments(self):
        self.assertEqual(self.sync("--remove", "x")[0], 2)
        self.assertEqual(self.sync("--add")[0], 2)

    def test_check_reports_each_kind_of_difference(self):
        self.sync("--add", "plugins/p1/hooks/h1")
        write(os.path.join(self.copy, "_a.py"), b"x = 1\n")
        write(os.path.join(self.copy, "extra.py"), b"")
        os.unlink(os.path.join(self.copy, "__init__.py"))
        rc, _, err = self.check()
        self.assertEqual(rc, 1)
        for text in ("plugins/p1/hooks/h1/_vendor/shellread", "無い: __init__.py", "余分: extra.py",
                     "中身が違う: _a.py", "sync_shellread.py"):
            self.assertIn(text, err)

    def test_check_sees_copies_at_any_depth(self):
        for rel in ("plugins/p1/hooks/h1/sub/_vendor/shellread", "plugins/p1/lib/_vendor/shellread"):
            with self.subTest(rel=rel):
                stray = os.path.join(self.root, *rel.split("/"))
                write(os.path.join(stray, "__init__.py"), b"")
                write(os.path.join(stray, "_a.py"), b"DRIFT\n")
                rc, _, err = self.check()
                self.assertEqual(rc, 1)
                self.assertIn(rel, err)
                shutil.rmtree(stray)
                self.assertEqual(self.check()[0], 0)

    def test_check_notices_a_canonical_change_until_resynced(self):
        self.sync("--add", "plugins/p1/hooks/h1")
        write(os.path.join(self.canon, "_b.py"), b"y = 2\n")
        self.assertEqual(self.check()[0], 1)
        rc, out, _ = self.sync()
        self.assertEqual(rc, 0)
        self.assertIn("作り直した: plugins/p1/hooks/h1/_vendor/shellread", out)
        self.assertEqual(self.check()[0], 0)
        rc, out, _ = self.sync()
        self.assertIn("同じ: plugins/p1/hooks/h1/_vendor/shellread", out)

    def test_every_copy_is_synced_and_checked(self):
        hook2 = os.path.join(self.root, "plugins", "p2", "hooks", "h2")
        os.makedirs(hook2)
        self.sync("--add", "plugins/p1/hooks/h1")
        self.sync("--add", "plugins/p2/hooks/h2")
        write(os.path.join(hook2, "_vendor", "shellread", "_a.py"), b"stale\n")
        rc, _, err = self.check()
        self.assertEqual(rc, 1)
        self.assertIn("plugins/p2/hooks/h2/_vendor/shellread", err)
        self.assertNotIn("p1", err)
        self.sync()
        self.assertEqual(self.check()[0], 0)

    def test_pycache_in_a_copy_is_ignored(self):
        self.sync("--add", "plugins/p1/hooks/h1")
        write(os.path.join(self.copy, "__pycache__", "_a.cpython-312.pyc"), b"\x01")
        self.assertEqual(self.check()[0], 0)

    def test_missing_vendor_init_fails_the_check(self):
        self.sync("--add", "plugins/p1/hooks/h1")
        os.unlink(os.path.join(self.hook, "_vendor", "__init__.py"))
        rc, _, err = self.check()
        self.assertEqual(rc, 1)
        self.assertIn("__init__.py", err)

    @unittest.skipUnless(hasattr(os, "symlink") and os.name == "posix", "symlink を作れる環境でだけ確かめる")
    def test_symlinked_copy_is_a_difference_and_is_replaced_by_a_real_directory(self):
        os.makedirs(os.path.join(self.hook, "_vendor"))
        os.symlink(self.canon, self.copy)
        rc, _, err = self.check()
        self.assertEqual(rc, 1)
        self.assertIn("symlink", err)
        self.assertEqual(self.sync()[0], 0)
        self.assertFalse(os.path.islink(self.copy))
        self.assertTrue(os.path.exists(os.path.join(self.canon, "_a.py")))   # 正本は消えていない
        self.assertEqual(self.check()[0], 0)
        # コピーの中のファイルが symlink になっている形も違いとして数える
        os.unlink(os.path.join(self.copy, "_a.py"))
        os.symlink(os.path.join(self.canon, "_a.py"), os.path.join(self.copy, "_a.py"))
        rc, _, err = self.check()
        self.assertEqual(rc, 1)
        self.assertIn("symlink: _a.py", err)

    @unittest.skipUnless(hasattr(os, "symlink") and os.name == "posix", "symlink を作れる環境でだけ確かめる")
    def test_add_does_not_write_through_a_symlink_that_leaves_the_plugins(self):
        outside = os.path.join(self.root, "outside")
        os.makedirs(outside)
        os.symlink(outside, os.path.join(self.root, "plugins", "p1", "hooks", "h2"))
        rc, _, err = self.sync("--add", "plugins/p1/hooks/h2")
        self.assertEqual(rc, 1)
        self.assertIn("hook のディレクトリではない", err)
        self.assertEqual(os.listdir(outside), [])

    def test_missing_canonical_fails_both(self):
        os.unlink(os.path.join(self.canon, "__init__.py"))
        self.assertEqual(self.check()[0], 1)
        self.assertEqual(self.sync()[0], 1)


class RealRepository(unittest.TestCase):
    def test_copies_in_this_repository_match(self):
        rc, out, err = run(check_shellread_sync.main)
        self.assertEqual(rc, 0, err)

    def test_canonical_has_only_python_sources(self):
        files = sync_shellread.package_files(sync_shellread.canonical_dir())
        self.assertIn("__init__.py", files)
        self.assertTrue(all(name.endswith(".py") for name in files), sorted(files))


if __name__ == "__main__":
    unittest.main()
