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
        # `claude` / `anthropic` / `anthropics` が語として入る名前は、位置によらず warning
        # (2.1.332 / 2.1.333 実測: `reads as one of Anthropic's own`)。warning を 0 に保つため作らない。
        # `official` と離れている `official-x-claude` もこちら
        for name in ("my-claude-notes", "notes-for-claude", "my-claude", "my-anthropic", "x-anthropics-y", "official-x-claude"):
            reason = kit_common.check_plugin_name(name)
            self.assertIsNotNone(reason, name)
            self.assertIn("warning を出す", reason)
        # 同じ実測で通った名前 (語の一部に含むだけのもの)
        for name in ("cc-devtool", "plugin-kit", "cc-plugin", "official-tools", "claudenotes", "claudes-notes", "my-claude2"):
            self.assertIsNone(kit_common.check_plugin_name(name), name)


class WriteJsonTest(unittest.TestCase):
    def test_writes_utf8_indent2_newline(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "a" / "b.json"
            kit_common.write_json(path, {"説明": "日本語", "n": [1]}, root=Path(tmp))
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
                kit_common.write_json(path, {}, root=Path(tmp))
                self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o644)
                os.umask(0o027)
                path2 = Path(tmp) / "new2.json"
                kit_common.write_json(path2, {}, root=Path(tmp))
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
                    kit_common.write_json(path, {"m": mode}, root=Path(tmp))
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
            kit_common.write_json(link, {"x": 1}, root=Path(tmp))
            self.assertTrue(link.is_symlink())
            self.assertEqual(json.loads(real.read_text(encoding="utf-8")), {"x": 1})
            self.assertEqual(stat.S_IMODE(real.stat().st_mode), 0o644)
            self.assertEqual(sorted(p.name for p in real.parent.iterdir()), ["marketplace.json"])

    def test_unencodable_text_creates_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            with self.assertRaises(UnicodeEncodeError):
                kit_common.write_text(root / "d" / "README.md", "bad\udcff", root=root)
            with self.assertRaises(UnicodeEncodeError):
                kit_common.write_json(root / "e" / "x.json", {"d": "bad\udcff"}, root=root)
            self.assertEqual(list(root.iterdir()), [])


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
        with self.assertRaises(kit_common.OutsideRootError):
            kit_common.write_json(link, {"x": 1}, root=self.root)
        with self.assertRaises(kit_common.OutsideRootError):
            kit_common.write_text(link, "x", root=self.root)
        self.assert_untouched()

    def test_directory_symlink_to_outside(self):
        (self.root / ".claude-plugin").symlink_to(self.outside, target_is_directory=True)
        for path in (self.root / ".claude-plugin" / "settings.json", self.root / ".claude-plugin" / "new.json"):
            with self.subTest(path=path.name):
                with self.assertRaises(kit_common.OutsideRootError):
                    kit_common.write_json(path, {"x": 1}, root=self.root)
                with self.assertRaises(kit_common.OutsideRootError):
                    kit_common.write_text(path, "x", root=self.root)
        with self.assertRaises(kit_common.OutsideRootError):
            kit_common.make_dir(self.root / ".claude-plugin" / "sub", root=self.root)
        self.assert_untouched()

    def test_dotdot_and_absolute(self):
        for path in (self.root / ".." / "outside" / "x.json", self.outside / "y.json"):
            with self.subTest(path=str(path)):
                with self.assertRaises(kit_common.OutsideRootError):
                    kit_common.write_json(path, {}, root=self.root)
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
