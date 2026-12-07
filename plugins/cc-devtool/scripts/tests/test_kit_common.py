"""kit_common: 名前の検査と、validate の出力の整形・分類。"""
from __future__ import annotations

import json
import os
import stat
import tempfile
import unittest
from pathlib import Path

import kit_common
from tests import _samples


class NameCheckTest(unittest.TestCase):
    def test_kebab(self):
        for ok in ("a", "my-plugin", "p2", "a-1-b"):
            self.assertIsNone(kit_common.check_kebab("x", ok), ok)
        for bad in ("My-plugin", "-a", "a-", "a--b", "1abc", "a_b", "a b", ""):
            self.assertIsNotNone(kit_common.check_kebab("x", bad), bad)

    def test_marketplace_reserved(self):
        for name in ("claude-plugins-official", "inline", "healthcare", "claudeai-foo", "constructor"):
            self.assertIsNotNone(kit_common.check_marketplace_name(name), name)
        # JavaScript の組み込みの名前は docs の綴りのまま持つ (kebab-case でないものは kebab の検査でも落ちる)
        for name in ("hasOwnProperty", "toString", "valueOf"):
            self.assertIn(name, kit_common.RESERVED_MARKETPLACE_NAMES)
        for name in ("team-tools", "my-marketplace", "claude-ish-tools"):
            self.assertIsNone(kit_common.check_marketplace_name(name), name)

    def test_plugin_reserved(self):
        # CLI 2.1.332 の validate が error にした名前のうち、文面の規則に当たるもの
        for name in (
            "cc-plugin-kit",
            "claude-helper",
            "anthropic-x",
            "anthropics-x",
            "claude",
            "anthropic",
            "anthropics",
            "claude-code",
            "claude-mods",
            # `official` と隣り合うときだけ error (2.1.332 / 2.1.333 実測)
            "my-claude-official",
            "x-official-anthropic",
            "official-claude",
        ):
            reason = kit_common.check_plugin_name(name)
            self.assertIsNotNone(reason, name)
            self.assertIn("error にする", reason)
        # ハイフンを除いた形でも照合される (2.1.337 実測)
        for name in (
            "claudecode",
            "claudemods",
            "clau-de",
            "an-thropic-code",
            "claudeofficial",
            "x-claudeofficial",
            "official-claudecode",
            "officialclaudex",
            "xclaudeofficial",
            "anthropicofficials",
            "ccplugin-kit",
            "ccplugin-x",
            "cc-plug-in-x",
            "cl-aude-notes",
            "anthropi-c",
            "claudec-ode",
        ):
            reason = kit_common.check_plugin_name(name)
            self.assertIsNotNone(reason, name)
            self.assertIn("error にする", reason)
        # `claude` / `anthropic` / `anthropics` が語として入る名前は、位置によらず warning
        # (2.1.332 / 2.1.333 実測: `reads as one of Anthropic's own`)。warning を 0 に保つため作らない。
        # `official` と離れている `official-x-claude` もこちら
        for name in ("my-claude-notes", "notes-for-claude", "my-claude", "my-anthropic", "x-anthropics-y", "official-x-claude"):
            reason = kit_common.check_plugin_name(name)
            self.assertIsNotNone(reason, name)
            self.assertIn("warning を出す", reason)
        # 同じ実測で通った名前 (語の一部に含むだけのもの)
        for name in (
            "cc-devtool", "plugin-kit", "cc-plugin", "official-tools", "claudenotes", "claudes-notes", "my-claude2",
            # 2.1.337 実測で何も出なかった、ハイフンを除くと近い形
            "cc-pluginx", "ccplugins-kit", "x-ccplugin-kit", "claudecodes", "my-claudecode", "x-claudecode", "claudecode-x",
            "claudemods-x", "anthropiccode", "anthropicsofficial", "x-anthropicsofficial", "clau-des-x", "x-cl-aude-y", "my-cl-aude",
            "official-x-clau-de",
        ):
            self.assertIsNone(kit_common.check_plugin_name(name), name)


class WriteJsonTest(unittest.TestCase):
    def test_writes_utf8_indent2_newline(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "a" / "b.json"
            kit_common.Writer(Path(tmp)).write_json(path, {"説明": "日本語", "n": [1]})
            text = path.read_text(encoding="utf-8")
            self.assertTrue(text.endswith("}\n"))
            self.assertIn('"説明": "日本語"', text)
            self.assertIn('\n  "n": [\n    1\n  ]', text)
            self.assertEqual(json.loads(text), {"説明": "日本語", "n": [1]})
            self.assertEqual([p.name for p in path.parent.iterdir()], ["b.json"])

    @unittest.skipIf(os.name == "nt", "POSIX の mode と umask を見る")
    def test_new_file_follows_umask(self):
        old = os.umask(0o022)
        try:
            with tempfile.TemporaryDirectory() as tmp:
                path = Path(tmp) / "new.json"
                kit_common.Writer(Path(tmp)).write_json(path, {})
                self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o644)
                os.umask(0o027)
                path2 = Path(tmp) / "new2.json"
                kit_common.Writer(Path(tmp)).write_json(path2, {})
                self.assertEqual(stat.S_IMODE(path2.stat().st_mode), 0o640)
        finally:
            os.umask(old)

    @unittest.skipIf(os.name == "nt", "POSIX の mode を見る")
    def test_existing_file_keeps_mode(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "m.json"
            path.write_text("{}", encoding="utf-8")
            for mode in (0o644, 0o664, 0o600):
                with self.subTest(mode=oct(mode)):
                    path.chmod(mode)
                    kit_common.Writer(Path(tmp)).write_json(path, {"m": mode}, replace=True)
                    self.assertEqual(stat.S_IMODE(path.stat().st_mode), mode)

    @unittest.skipIf(os.name == "nt", "symlink を作る")
    def test_symlink_inside_root_updates_link_target(self):
        with tempfile.TemporaryDirectory() as tmp:
            real = Path(tmp) / "real" / "marketplace.json"
            real.parent.mkdir()
            real.write_text("{}", encoding="utf-8")
            real.chmod(0o644)
            link = Path(tmp) / "link.json"
            link.symlink_to(real)
            kit_common.Writer(Path(tmp)).write_json(link, {"x": 1}, replace=True)
            self.assertTrue(link.is_symlink())
            self.assertEqual(json.loads(real.read_text(encoding="utf-8")), {"x": 1})
            self.assertEqual(stat.S_IMODE(real.stat().st_mode), 0o644)
            self.assertEqual(sorted(p.name for p in real.parent.iterdir()), ["marketplace.json"])

    def test_unencodable_text_creates_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            writer = kit_common.Writer(root)
            with self.assertRaises(UnicodeEncodeError):
                writer.write_text(root / "d" / "README.md", "bad\udcff")
            with self.assertRaises(UnicodeEncodeError):
                writer.write_json(root / "e" / "x.json", {"d": "bad\udcff"})
            self.assertEqual(list(root.iterdir()), [])
            self.assertEqual(writer.created, [])


class WriterInvariantTest(unittest.TestCase):
    """Writer の不変条件: 実体のパスだけを使う / 作った物だけを片付ける / 既存の物に上書きしない。"""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.base = Path(self._tmp.name).resolve()
        self.root = self.base / "root"
        self.root.mkdir()
        self.writer = kit_common.Writer(self.root)

    def tearDown(self):
        self._tmp.cleanup()

    def test_dotdot_through_missing_dirs_uses_the_real_path(self):
        # `x` が無いと、字面のまま mkdir(parents=True) すれば root の外に evil/ ができる
        path = self.root / "x" / ".." / ".." / "evil" / ".." / "root" / "sub" / "a.txt"
        real = self.writer.write_text(path, "a")
        self.assertEqual(real, self.root / "sub" / "a.txt")
        self.assertEqual((self.root / "sub" / "a.txt").read_text(encoding="utf-8"), "a")
        self.assertEqual(sorted(p.name for p in self.base.iterdir()), ["root"])
        self.assertEqual(sorted(p.name for p in self.root.iterdir()), ["sub"])
        self.writer.make_dir(self.root / "y" / ".." / ".." / "evil2" / ".." / "root" / "d")
        self.assertEqual(sorted(p.name for p in self.base.iterdir()), ["root"])
        self.assertTrue((self.root / "d").is_dir())

    def test_does_not_overwrite_existing_files_by_default(self):
        existing = self.root / "plugin.json"
        existing.write_text("利用者の", encoding="utf-8")
        for write in (lambda: self.writer.write_text(existing, "x"), lambda: self.writer.write_json(existing, {})):
            with self.assertRaises(FileExistsError):
                write()
        self.assertEqual(existing.read_text(encoding="utf-8"), "利用者の")
        self.assertEqual(self.writer.created, [])
        (self.root / "dir").mkdir()
        with self.assertRaises(FileExistsError):
            self.writer.make_dir(self.root / "dir", new=True)
        self.assertEqual(self.writer.created, [])

    def test_rollback_removes_only_what_it_created(self):
        shared = self.root / "shared"
        shared.mkdir()
        (shared / "user.txt").write_text("keep", encoding="utf-8")
        existing = self.root / "existing.json"
        existing.write_text("{}", encoding="utf-8")
        self.writer.write_text(shared / "new" / "deep" / "a.txt", "a")
        self.writer.write_json(existing, {"x": 1}, replace=True)
        self.writer.make_dir(self.root / "made", new=True)
        self.assertEqual(
            self.writer.created,
            [shared / "new", shared / "new" / "deep", shared / "new" / "deep" / "a.txt", self.root / "made"],
        )
        # 片付けまでの間に、作ったディレクトリへ別の誰かが置いたファイルも消さない (rmtree しない)
        (self.root / "made" / "other.txt").write_text("other", encoding="utf-8")
        self.writer.rollback()
        self.assertEqual(sorted(p.name for p in shared.iterdir()), ["user.txt"])
        self.assertTrue(existing.is_file())  # 置き換えたが、作ってはいないので消さない
        self.assertTrue((self.root / "made" / "other.txt").is_file())
        self.assertEqual(self.writer.created, [])

    def test_never_creates_parents_of_root(self):
        writer = kit_common.Writer(self.base / "new" / "mp")
        with self.assertRaises(kit_common.OutsideRootError):
            writer.write_text(self.base / "new" / "mp" / "a.txt", "a")
        self.assertFalse((self.base / "new").exists())
        writer = kit_common.Writer(self.base / "mp2")
        writer.make_dir(self.base / "mp2", new=True)  # root 自身は作ってよい
        self.assertEqual(writer.created, [self.base / "mp2"])

    def test_unresolvable_paths_are_outside(self):
        with self.assertRaises(kit_common.OutsideRootError):
            self.writer.write_text(self.root / "a\x00b", "x")
        if os.name != "nt":
            loop = self.root / "loop"
            loop.symlink_to(loop)
            try:
                self.writer.write_text(loop / "x", "x")
            except (kit_common.OutsideRootError, OSError):
                pass
            self.assertTrue(loop.is_symlink())
            self.assertEqual(sorted(p.name for p in self.root.iterdir()), ["loop"])


@unittest.skipIf(os.name == "nt", "symlink を作る")
class OutsideRootTest(unittest.TestCase):
    """書き込み先の実体が root の外なら、どの書く部品も何も書かずに止まる。"""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        base = Path(self._tmp.name)
        self.root = base / "root"
        self.outside = base / "outside"
        self.root.mkdir()
        self.outside.mkdir()
        self.victim = self.outside / "settings.json"
        self.victim.write_text('{"keep": true}', encoding="utf-8")

    def tearDown(self):
        self._tmp.cleanup()

    def assert_untouched(self):
        self.assertEqual(self.victim.read_text(encoding="utf-8"), '{"keep": true}')
        self.assertEqual(sorted(p.name for p in self.outside.iterdir()), ["settings.json"])

    def test_file_symlink_to_outside(self):
        link = self.root / "marketplace.json"
        link.symlink_to(self.victim)
        writer = kit_common.Writer(self.root)
        with self.assertRaises(kit_common.OutsideRootError):
            writer.write_json(link, {"x": 1}, replace=True)
        with self.assertRaises(kit_common.OutsideRootError):
            writer.write_text(link, "x", replace=True)
        self.assert_untouched()

    def test_directory_symlink_to_outside(self):
        (self.root / ".claude-plugin").symlink_to(self.outside, target_is_directory=True)
        writer = kit_common.Writer(self.root)
        for path in (self.root / ".claude-plugin" / "settings.json", self.root / ".claude-plugin" / "new.json"):
            with self.subTest(path=path.name):
                with self.assertRaises(kit_common.OutsideRootError):
                    writer.write_json(path, {"x": 1}, replace=True)
                with self.assertRaises(kit_common.OutsideRootError):
                    writer.write_text(path, "x")
        with self.assertRaises(kit_common.OutsideRootError):
            writer.make_dir(self.root / ".claude-plugin" / "sub")
        self.assert_untouched()
        self.assertEqual(writer.created, [])

    def test_dotdot_and_absolute(self):
        writer = kit_common.Writer(self.root)
        for path in (self.root / ".." / "outside" / "x.json", self.outside / "y.json"):
            with self.subTest(path=str(path)):
                with self.assertRaises(kit_common.OutsideRootError):
                    writer.write_json(path, {}, replace=True)
        self.assert_untouched()


class StripDirectoryChecksTest(unittest.TestCase):
    def test_drops_block_and_keeps_verdict(self):
        out = kit_common.strip_directory_checks(_samples.PLUGIN_WARNING_WITH_DIRECTORY_CHECKS)
        self.assertNotIn("Plugin directory checks", out)
        self.assertNotIn("ICON_MISSING", out)
        self.assertNotIn("README_MISSING", out)
        self.assertNotIn("About these checks", out)
        self.assertNotIn("safety scan", out)
        self.assertIn("Unknown field 'bogus'", out)
        self.assertIn("Provides:", out)
        self.assertTrue(out.endswith("✔ Validation passed with warnings"))

    def test_no_double_blank_lines(self):
        out = kit_common.strip_directory_checks(_samples.PLUGIN_WARNING_WITH_DIRECTORY_CHECKS)
        self.assertNotIn("\n\n\n", out)

    def test_marketplace_output_untouched(self):
        out = kit_common.strip_directory_checks(_samples.MARKETPLACE_WARNINGS_WITH_ADVICE)
        self.assertEqual(out, _samples.MARKETPLACE_WARNINGS_WITH_ADVICE.rstrip())

    def test_strips_ansi(self):
        colored = "\x1b[33m⚠ Found 1 warning:\x1b[0m\n  ❯ a: b\n\x1b[32m✔ Validation passed with warnings\x1b[0m\n"
        out = kit_common.strip_directory_checks(colored)
        self.assertNotIn("\x1b", out)
        self.assertEqual(kit_common.classify_validate(0, out), "warning")

    def test_block_without_verdict_drops_rest(self):
        # 判定の行の形が変わったら、塊から後ろは落ちる (残った manifest の部分で判定する)
        text = "⚠ Found 1 warning:\n  ❯ a: b\nPlugin directory checks for /x.\n  ❯ icon: ICON_MISSING\nPASSED\n"
        out = kit_common.strip_directory_checks(text)
        self.assertNotIn("ICON_MISSING", out)
        self.assertEqual(kit_common.classify_validate(0, out), "warning")


class ClassifyTest(unittest.TestCase):
    def classify(self, code, text):
        return kit_common.classify_validate(code, kit_common.strip_directory_checks(text))

    def test_levels(self):
        self.assertEqual(self.classify(0, _samples.PLUGIN_WARNING_WITH_DIRECTORY_CHECKS), "warning")
        self.assertEqual(self.classify(0, _samples.PLUGIN_OK_WITH_DIRECTORY_WARNING), "ok")
        self.assertEqual(self.classify(1, _samples.PLUGIN_ERROR), "error")
        self.assertEqual(self.classify(0, _samples.MARKETPLACE_WARNINGS_WITH_ADVICE), "warning")
        self.assertEqual(self.classify(0, _samples.MARKETPLACE_OK), "ok")

    def test_directory_warning_alone_is_not_a_warning(self):
        # 出力を文字列 `warning` で grep すると ICON_MISSING の塊を拾って取り違える (塊を落とす理由)
        self.assertIn("warning", _samples.PLUGIN_OK_WITH_DIRECTORY_WARNING)
        self.assertEqual(self.classify(0, _samples.PLUGIN_OK_WITH_DIRECTORY_WARNING), "ok")
        stripped = kit_common.strip_directory_checks(_samples.PLUGIN_OK_WITH_DIRECTORY_WARNING)
        self.assertNotIn("warning", stripped)

    def test_nonzero_exit_is_error(self):
        self.assertEqual(kit_common.classify_validate(124, "(timeout)"), "error")


class ParseFindingsTest(unittest.TestCase):
    def test_marketplace(self):
        out = kit_common.strip_directory_checks(_samples.MARKETPLACE_WARNINGS_WITH_ADVICE)
        findings = kit_common.parse_findings(out)
        self.assertEqual([f["path"] for f in findings], ["bogusTop", "plugins[0].version"])
        self.assertEqual({f["level"] for f in findings}, {"warning"})

    def test_errors_and_advice_excluded(self):
        out = kit_common.strip_directory_checks(_samples.PLUGIN_ERROR)
        findings = kit_common.parse_findings(out)
        self.assertEqual([(f["level"], f["path"]) for f in findings], [("error", "name"), ("error", "version")])

    def test_provides_not_counted(self):
        out = kit_common.strip_directory_checks(_samples.PLUGIN_WARNING_WITH_DIRECTORY_CHECKS)
        self.assertEqual([f["path"] for f in kit_common.parse_findings(out)], ["bogus"])

    def test_plugin_json_path_in_marketplace(self):
        text = "⚠ Found 1 warning:\n\n  ❯ plugins[0] plugin.json → version: No version specified.\n\n✔ Validation passed with warnings\n"
        findings = kit_common.parse_findings(text)
        self.assertEqual(findings[0]["path"], "plugins[0] plugin.json → version")
        self.assertEqual(findings[0]["message"], "No version specified.")


if __name__ == "__main__":
    unittest.main()
