"""new_marketplace.py / new_plugin.py: 生成物と、作らずに止まる場合。

`claude plugin validate` を通るかは CI に claude が無いのでここでは見ない (README の検証手順で実機で確かめる)。
"""
from __future__ import annotations

import contextlib
import io
import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import new_marketplace
import new_plugin


def _run(module, *argv: str) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = module.main(list(argv))
    return code, out.getvalue(), err.getvalue()


def _load(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


class NewMarketplaceTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def test_creates_minimal_marketplace(self):
        target = self.tmp / "team-tools"
        code, out, err = _run(new_marketplace, str(target), "--owner", "Example Dev", "--description", "チームの plugin")
        self.assertEqual(code, 0, err)
        manifest = _load(target / ".claude-plugin" / "marketplace.json")
        self.assertEqual(
            manifest,
            {
                "name": "team-tools",
                "owner": {"name": "Example Dev"},
                "metadata": {"description": "チームの plugin"},
                "plugins": [],
            },
        )
        self.assertTrue((target / "plugins").is_dir())
        self.assertIn("/plugin install <plugin-name>@team-tools", (target / "README.md").read_text(encoding="utf-8"))
        self.assertIn(".claude/settings.local.json", (target / ".gitignore").read_text(encoding="utf-8"))
        self.assertFalse((target / ".git").exists())

    def test_name_and_email_options(self):
        target = self.tmp / "dir"
        code, _, err = _run(new_marketplace, str(target), "--owner", "o", "--description", "d", "--name", "my-market", "--email", "o@example.invalid")
        self.assertEqual(code, 0, err)
        manifest = _load(target / ".claude-plugin" / "marketplace.json")
        self.assertEqual(manifest["name"], "my-market")
        self.assertEqual(manifest["owner"], {"name": "o", "email": "o@example.invalid"})

    def test_initial_plugin(self):
        target = self.tmp / "team-tools"
        code, _, err = _run(new_marketplace, str(target), "--owner", "o", "--description", "d", "--plugin", "first", "--type", "hook", "--plugin-description", "最初")
        self.assertEqual(code, 0, err)
        manifest = _load(target / ".claude-plugin" / "marketplace.json")
        self.assertEqual(manifest["plugins"], [{"name": "first", "source": "./plugins/first", "description": "最初"}])
        self.assertEqual(_load(target / "plugins" / "first" / ".claude-plugin" / "plugin.json")["author"], {"name": "o"})
        self.assertTrue((target / "plugins" / "first" / "hooks" / "hooks.json").is_file())

    def test_refuses_reserved_and_existing(self):
        for name in ("claude-plugins-official", "inline", "claudeai-x", "Bad_Name"):
            with self.subTest(name=name):
                code, _, err = _run(new_marketplace, str(self.tmp / name), "--owner", "o", "--description", "d")
                self.assertEqual(code, 1)
                self.assertIn("ERROR", err)
                self.assertFalse((self.tmp / name).exists())
        (self.tmp / "exists").mkdir()
        code, _, err = _run(new_marketplace, str(self.tmp / "exists"), "--owner", "o", "--description", "d")
        self.assertEqual(code, 1)
        self.assertIn("既に在る", err)

    @unittest.skipIf(os.name == "nt", "symlink を作る")
    def test_dangling_symlink_dir_is_refused(self):
        # リンク先がまだ無い symlink を <dir> に渡しても、リンク先に marketplace を作らない
        outside = self.tmp / "outside"
        outside.mkdir()
        link = self.tmp / "link"
        link.symlink_to(outside / "new-mp", target_is_directory=True)
        code, _, err = _run(new_marketplace, str(link), "--owner", "o", "--description", "d", "--name", "ok-mp")
        self.assertEqual(code, 1, err)
        self.assertIn("既に在る", err)
        self.assertEqual(list(outside.iterdir()), [])
        self.assertTrue(link.is_symlink())

    def test_missing_parent_creates_nothing(self):
        # 書いてよいのは作るディレクトリの中だけ。その親が無ければ、親を作らずに止まる
        code, _, err = _run(new_marketplace, str(self.tmp / "no" / "such" / "team-tools"), "--owner", "o", "--description", "d")
        self.assertEqual(code, 1)
        self.assertIn("親ディレクトリが無い", err)
        self.assertEqual(list(self.tmp.iterdir()), [])

    def test_bad_initial_plugin_removes_marketplace(self):
        target = self.tmp / "team-tools"
        code, _, err = _run(new_marketplace, str(target), "--owner", "o", "--description", "d", "--plugin", "claude-helper")
        self.assertEqual(code, 1)
        self.assertIn("marketplace も消した", err)
        self.assertFalse(target.exists())

    def test_write_failure_cleans_up_and_exits_1(self):
        target = self.tmp / "team-tools"
        with mock.patch.object(new_marketplace.kit_common.Writer, "write_json", side_effect=OSError(28, "No space left on device")):
            code, _, err = _run(new_marketplace, str(target), "--owner", "o", "--description", "d")
        self.assertEqual(code, 1)
        self.assertIn("書き込みに失敗した", err)
        self.assertNotIn("Traceback", err)
        self.assertFalse(target.exists())

    def test_initial_plugin_write_failure_removes_marketplace(self):
        target = self.tmp / "team-tools"
        real_write = new_plugin.kit_common.Writer.write_json

        def failing(writer, path, data, **kw):
            if path.name == "plugin.json":
                raise PermissionError(13, "Permission denied", str(path))
            return real_write(writer, path, data, **kw)

        with mock.patch.object(new_plugin.kit_common.Writer, "write_json", autospec=True, side_effect=failing):
            code, _, err = _run(new_marketplace, str(target), "--owner", "o", "--description", "d", "--plugin", "first")
        self.assertEqual(code, 1)
        self.assertNotIn("Traceback", err)
        self.assertFalse(target.exists())

    def test_non_oserror_failure_cleans_up(self):
        # 不正な UTF-8 のバイトを含む引数 (surrogateescape で `\udcff` になる) は書けない。OSError ではない
        target = self.tmp / "c3"
        code, _, err = _run(new_marketplace, str(target), "--owner", "o", "--description", "bad\udcff")
        self.assertEqual(code, 1)
        self.assertIn("書き込みに失敗した", err)
        self.assertFalse(target.exists())
        code, _, err = _run(new_marketplace, str(target), "--owner", "o", "--description", "d", "--plugin", "first", "--plugin-description", "bad\udcff")
        self.assertEqual(code, 1)
        self.assertFalse(target.exists())
        self.assertEqual(_run(new_marketplace, str(target), "--owner", "o", "--description", "d")[0], 0)

    def test_requires_owner_and_description(self):
        with self.assertRaises(SystemExit):
            _run(new_marketplace, str(self.tmp / "x"), "--description", "d")
        with self.assertRaises(SystemExit):
            _run(new_marketplace, str(self.tmp / "x"), "--owner", "o")


class NewPluginTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name) / "team-tools"
        code, _, err = _run(new_marketplace, str(self.root), "--owner", "Owner", "--description", "d")
        assert code == 0, err
        self.mp_json = self.root / ".claude-plugin" / "marketplace.json"

    def tearDown(self):
        self._tmp.cleanup()

    def create(self, *argv: str) -> tuple[int, str, str]:
        return _run(new_plugin, *argv, "--root", str(self.root))

    def test_each_type(self):
        expected = {
            "skill": "skills/p-skill/SKILL.md",
            "agent": "agents/p-agent.md",
            "command": "commands/p-command.md",
            "hook": "hooks/hooks.json",
            "mcp": ".mcp.json",
        }
        for plugin_type, rel in expected.items():
            name = f"p-{plugin_type}"
            with self.subTest(type=plugin_type):
                code, out, err = self.create(name, "--type", plugin_type, "--description", f"{plugin_type} の確認")
                self.assertEqual(code, 0, err)
                plugin_dir = self.root / "plugins" / name
                self.assertTrue((plugin_dir / rel).is_file(), rel)
                self.assertTrue((plugin_dir / "README.md").is_file())
                self.assertTrue((plugin_dir / "CHANGELOG.md").is_file())
                self.assertIn(f"/plugin install {name}@team-tools", (plugin_dir / "README.md").read_text(encoding="utf-8"))
        names = [p["name"] for p in _load(self.mp_json)["plugins"]]
        self.assertEqual(names, [f"p-{t}" for t in expected])

    def test_skill_frontmatter_name_matches_dir(self):
        self.create("my-skill", "--description", "d")
        text = (self.root / "plugins" / "my-skill" / "skills" / "my-skill" / "SKILL.md").read_text(encoding="utf-8")
        self.assertTrue(text.startswith("---\nname: my-skill\ndescription: "))

    def test_hook_uses_plugin_root(self):
        self.create("my-hook", "--type", "hook", "--description", "d")
        hooks = _load(self.root / "plugins" / "my-hook" / "hooks" / "hooks.json")
        command = hooks["hooks"]["PreToolUse"][0]["hooks"][0]["command"]
        self.assertIn("${CLAUDE_PLUGIN_ROOT}/hooks/example.py", command)
        compile((self.root / "plugins" / "my-hook" / "hooks" / "example.py").read_text(encoding="utf-8"), "example.py", "exec")

    def test_version_only_in_plugin_json_and_metadata_synced(self):
        code, _, err = self.create("p", "--description", "説明", "--keyword", "a", "--keyword", "b", "--category", "tools", "--license", "MIT")
        self.assertEqual(code, 0, err)
        manifest = _load(self.root / "plugins" / "p" / ".claude-plugin" / "plugin.json")
        entry = _load(self.mp_json)["plugins"][0]
        self.assertEqual(manifest["version"], "0.1.0")
        self.assertNotIn("version", entry)
        self.assertEqual(manifest["description"], entry["description"])
        self.assertEqual(manifest["keywords"], entry["keywords"])
        self.assertEqual(manifest["author"], {"name": "Owner"})
        self.assertEqual(manifest["license"], "MIT")
        self.assertEqual(entry["category"], "tools")
        self.assertEqual(entry["source"], "./plugins/p")

    def test_keeps_existing_keys_and_order(self):
        data = _load(self.mp_json)
        data = {"name": data["name"], "owner": data["owner"], "x-extra": {"keep": True}, "metadata": data["metadata"], "plugins": [{"name": "old", "source": "./plugins/old", "description": "o"}]}
        self.mp_json.write_text(json.dumps(data), encoding="utf-8")
        code, _, err = self.create("new-one", "--description", "d")
        self.assertEqual(code, 0, err)
        after = _load(self.mp_json)
        self.assertEqual(list(after), ["name", "owner", "x-extra", "metadata", "plugins"])
        self.assertEqual([p["name"] for p in after["plugins"]], ["old", "new-one"])

    def test_plugin_root_metadata(self):
        data = _load(self.mp_json)
        data["metadata"]["pluginRoot"] = "./packages"
        self.mp_json.write_text(json.dumps(data), encoding="utf-8")
        code, _, err = self.create("p", "--description", "d")
        self.assertEqual(code, 0, err)
        self.assertTrue((self.root / "packages" / "p" / ".claude-plugin" / "plugin.json").is_file())
        self.assertEqual(_load(self.mp_json)["plugins"][0]["source"], "p")

    def test_entry_source_resolves_to_the_created_plugin_for_every_plugin_root_spelling(self):
        # CLI (2.1.337 実測) が名前だけの source を解決するのは、各段が空・`.`・`..` でない相対パスの pluginRoot だけ。
        # それ以外 (`..` を含む・root の内側を指す絶対パス・`a//b`・`./a/./b` ・バックスラッシュ) では名前だけだと
        # `Bare source name ... cannot resolve` の error になるので、root から見た `./` 始まりの相対パスにする
        plain = {"./packages": "p", "packages": "p", "packages/": "p", "./packages/": "p", "./a/b": "p", ".": "p", "./": "p"}
        other = ["./x/../packages", "x/../packages", "./packages/../packages", "packages/.", "a//b", "./a/./b", ".//packages", "packages\\sub", "ABS"]
        for plugin_root in [*plain, *other]:
            with self.subTest(plugin_root=plugin_root):
                if plugin_root == "ABS":
                    plugin_root = str(self.root.resolve() / "packages")
                self._set_plugin_root(plugin_root)
                data = _load(self.mp_json)
                data["plugins"] = []
                self.mp_json.write_text(json.dumps(data), encoding="utf-8")
                code, _, err = self.create("demo", "--description", "d")
                self.assertEqual(code, 0, err)
                [entry] = _load(self.mp_json)["plugins"]
                if plugin_root in plain:
                    self.assertEqual(entry["source"], "demo")
                    resolved = self.root.resolve() / os.path.normpath(plugin_root) / "demo"
                else:
                    self.assertTrue(entry["source"].startswith("./"), entry["source"])
                    self.assertNotIn("..", entry["source"].split("/"))
                    resolved = self.root.resolve() / entry["source"]
                created = [p for p in self.root.resolve().rglob("plugin.json") if p.parent.name == ".claude-plugin"]
                self.assertEqual([p.parent.parent for p in created if p.parent.parent.name == "demo"], [resolved.resolve()])
                for p in created:
                    shutil.rmtree(p.parent.parent)

    def test_entry_source_for_dotdot_and_absolute_plugin_root_is_exact(self):
        self._set_plugin_root("./x/../plugins")
        code, _, err = self.create("demo", "--description", "d")
        self.assertEqual(code, 0, err)
        self.assertEqual(_load(self.mp_json)["plugins"][0]["source"], "./plugins/demo")
        self._set_plugin_root(str(self.root.resolve() / "pkgs" / "sub"))
        code, _, err = self.create("demo2", "--description", "d")
        self.assertEqual(code, 0, err)
        self.assertEqual(_load(self.mp_json)["plugins"][1]["source"], "./pkgs/sub/demo2")

    def test_entry_source_follows_symlink_inside_root_for_dotdot_plugin_root(self):
        real = self.root / "real-plugins"
        real.mkdir()
        (self.root / "plugins").rmdir()
        (self.root / "plugins").symlink_to(real, target_is_directory=True)
        self._set_plugin_root("./x/../plugins")
        code, _, err = self.create("demo", "--description", "d")
        self.assertEqual(code, 0, err)
        self.assertEqual(_load(self.mp_json)["plugins"][0]["source"], "./real-plugins/demo")

    def _assert_refused_without_writes(self, argv, needle, outside: Path):
        before = self.mp_json.read_text(encoding="utf-8")
        code, _, err = self.create(*argv)
        self.assertEqual(code, 1, err)
        self.assertIn(needle, err)
        self.assertEqual(self.mp_json.read_text(encoding="utf-8"), before)
        self.assertFalse(any(outside.rglob("*")), list(outside.rglob("*")))

    def test_plugin_root_outside_root_is_refused(self):
        outside = Path(self._tmp.name) / "outside"
        outside.mkdir()
        for plugin_root in ("../outside", str(outside), "./packages/../../outside"):
            with self.subTest(plugin_root=plugin_root):
                data = _load(self.mp_json)
                data["metadata"]["pluginRoot"] = plugin_root
                self.mp_json.write_text(json.dumps(data), encoding="utf-8")
                self._assert_refused_without_writes(("demo", "--description", "d"), "--root の外", outside)

    def _set_plugin_root(self, plugin_root: str) -> None:
        data = _load(self.mp_json)
        data["metadata"]["pluginRoot"] = plugin_root
        self.mp_json.write_text(json.dumps(data), encoding="utf-8")

    def test_plugin_root_through_missing_dirs_creates_nothing_outside(self):
        # `..` が存在しないディレクトリを経由しても、実体のパス (root/plugins/demo) にだけ作る。
        # 字面のまま mkdir(parents=True) すると root の外に evil/ と root 内に x/ ができる
        base = Path(self._tmp.name)
        for plugin_root in ("x/../../evil/../team-tools/plugins", str(base / "abs-evil" / "sub" / ".." / ".." / "team-tools" / "plugins")):
            with self.subTest(plugin_root=plugin_root):
                self._set_plugin_root(plugin_root)
                code, _, err = self.create("demo", "--description", "d", "--skip-marketplace-update")
                self.assertEqual(code, 0, err)
                self.assertTrue((self.root / "plugins" / "demo" / ".claude-plugin" / "plugin.json").is_file())
                self.assertEqual(sorted(p.name for p in base.iterdir()), ["team-tools"])
                self.assertFalse((self.root / "x").exists())
                for p in sorted((self.root / "plugins" / "demo").rglob("*"), reverse=True):
                    p.rmdir() if p.is_dir() else p.unlink()
                (self.root / "plugins" / "demo").rmdir()

    def _existing_plugin(self) -> dict[Path, str]:
        demo = self.root / "plugins" / "demo"
        (demo / ".claude-plugin").mkdir(parents=True)
        files = {
            demo / ".claude-plugin" / "plugin.json": '{"name": "demo", "version": "9.9.9"}',
            demo / "README.md": "利用者の README",
            demo / "src.py": "print('keep')\n",
        }
        for path, body in files.items():
            path.write_text(body, encoding="utf-8")
        return files

    def test_existing_plugin_behind_dotdot_is_not_overwritten(self):
        files = self._existing_plugin()
        self._set_plugin_root("x/../../evil/../team-tools/plugins")
        for extra in (("--skip-marketplace-update",), ()):
            with self.subTest(extra=extra):
                code, _, err = self.create("demo", "--description", "d", *extra)
                self.assertEqual(code, 1, err)
                self.assertIn("既に在る", err)
                for path, body in files.items():
                    self.assertEqual(path.read_text(encoding="utf-8"), body)
                self.assertFalse((Path(self._tmp.name) / "evil").exists())
                self.assertFalse((self.root / "x").exists())

    @unittest.skipIf(os.name == "nt" or (hasattr(os, "geteuid") and os.geteuid() == 0), "POSIX の権限を見る (root では効かない)")
    def test_failure_never_removes_existing_plugin(self):
        # 既存の plugin の README が読み取り専用でも、上書きを試みずに止まる。片付けで既存の物を消さない
        files = self._existing_plugin()
        readme = self.root / "plugins" / "demo" / "README.md"
        readme.chmod(0o444)
        self._set_plugin_root("x/../../evil/../team-tools/plugins")
        code, _, err = self.create("demo", "--description", "d")
        self.assertEqual(code, 1, err)
        for path, body in files.items():
            self.assertTrue(path.is_file(), f"既存のファイルが消えた: {path}")
            self.assertEqual(path.read_text(encoding="utf-8"), body)

    @unittest.skipIf(os.name == "nt" or (hasattr(os, "geteuid") and os.geteuid() == 0), "POSIX の権限を見る (root では効かない)")
    def test_rollback_removes_only_what_this_run_created(self):
        # plugin のファイルを書いたあと marketplace.json の書き込みで失敗させる。片付けはこの実行が作った
        # packages/team/sub/demo までを消し、前から在った packages/ (利用者のファイル入り) は消さない
        shared = self.root / "packages"
        shared.mkdir()
        (shared / "note.txt").write_text("keep", encoding="utf-8")
        self._set_plugin_root("./packages/team/sub")
        before = self.mp_json.read_text(encoding="utf-8")
        self.mp_json.parent.chmod(0o555)
        try:
            code, _, err = self.create("demo", "--description", "d")
        finally:
            self.mp_json.parent.chmod(0o755)
        self.assertEqual(code, 1, err)
        self.assertIn("書き込みに失敗した", err)
        self.assertEqual(sorted(p.name for p in shared.iterdir()), ["note.txt"])
        self.assertEqual(self.mp_json.read_text(encoding="utf-8"), before)

    @unittest.skipIf(os.name == "nt", "symlink を作る")
    def test_symlink_loop_is_refused_without_traceback(self):
        # 3.11 / 3.12 の Path.resolve() は symlink の輪で RuntimeError を投げる。plugins/ と pluginRoot の両方
        (self.root / "plugins").rmdir()
        (self.root / "plugins").symlink_to(self.root / "plugins")
        (self.root / "loop").symlink_to(self.root / "loop")
        for plugin_root in (None, "loop"):
            with self.subTest(plugin_root=plugin_root):
                if plugin_root:
                    self._set_plugin_root(plugin_root)
                try:
                    code, _, err = self.create("demo", "--description", "d")
                except RuntimeError as exc:
                    self.fail(f"traceback で落ちた: {exc!r}")
                self.assertEqual(code, 1, err)
                self.assertIn("ERROR", err)

    def test_marketplace_json_that_cannot_be_rewritten_is_left_alone(self):
        # 1e400 は JSON として正しいが、読むと inf になり、そのまま書くと厳密な JSON でない Infinity になる
        text = self.mp_json.read_text(encoding="utf-8").rstrip().rstrip("}") + ', "x-big": 1e400}\n'
        self.mp_json.write_text(text, encoding="utf-8")
        code, _, err = self.create("demo", "--description", "d")
        self.assertEqual(code, 1, err)
        self.assertIn("同じ値で書き直せない", err)  # 書く段で落ちて片付けたのではなく、何も作る前に止まった
        self.assertEqual(self.mp_json.read_text(encoding="utf-8"), text)
        self.assertEqual(list((self.root / "plugins").iterdir()), [])

    def test_symlinked_plugins_dir_outside_root_is_refused(self):
        outside = Path(self._tmp.name) / "outside"
        outside.mkdir()
        (self.root / "plugins").rmdir()
        (self.root / "plugins").symlink_to(outside, target_is_directory=True)
        self._assert_refused_without_writes(("demo", "--description", "d"), "--root の外", outside)
        data = _load(self.mp_json)
        data["metadata"]["pluginRoot"] = "./plugins"
        self.mp_json.write_text(json.dumps(data), encoding="utf-8")
        self._assert_refused_without_writes(("demo", "--description", "d"), "--root の外", outside)

    def test_symlink_inside_root_is_allowed(self):
        real = self.root / "real-plugins"
        real.mkdir()
        (self.root / "plugins").rmdir()
        (self.root / "plugins").symlink_to(real, target_is_directory=True)
        code, _, err = self.create("demo", "--description", "d")
        self.assertEqual(code, 0, err)
        self.assertTrue((real / "demo" / ".claude-plugin" / "plugin.json").is_file())

    def test_write_failure_cleans_up_and_exits_1(self):
        before = self.mp_json.read_text(encoding="utf-8")
        real_write = new_plugin.kit_common.Writer.write_json

        def failing(writer, path, data, **kw):
            if path.name == "marketplace.json":
                raise PermissionError(13, "Permission denied", str(path))
            return real_write(writer, path, data, **kw)

        with mock.patch.object(new_plugin.kit_common.Writer, "write_json", autospec=True, side_effect=failing):
            code, _, err = self.create("demo", "--description", "d")
        self.assertEqual(code, 1)
        self.assertIn("書き込みに失敗した", err)
        self.assertNotIn("Traceback", err)
        self.assertFalse((self.root / "plugins" / "demo").exists())
        self.assertEqual(self.mp_json.read_text(encoding="utf-8"), before)
        # 片付けたので、同じコマンドで作り直せる
        self.assertEqual(self.create("demo", "--description", "d")[0], 0)

    def test_non_oserror_failure_cleans_up(self):
        before = self.mp_json.read_text(encoding="utf-8")
        code, _, err = self.create("demo", "--description", "bad\udcff")
        self.assertEqual(code, 1)
        self.assertIn("書き込みに失敗した", err)
        self.assertFalse((self.root / "plugins" / "demo").exists())
        self.assertEqual(self.mp_json.read_text(encoding="utf-8"), before)
        self.assertEqual(self.create("demo", "--description", "d")[0], 0)

    def _move_outside(self) -> tuple[Path, Path]:
        """marketplace.json の実体を root の外へ移す準備。(外のディレクトリ, 外の marketplace.json の写し)"""
        outside = Path(self._tmp.name) / "outside"
        outside.mkdir()
        victim = outside / "marketplace.json"
        victim.write_text(self.mp_json.read_text(encoding="utf-8"), encoding="utf-8")
        return outside, victim

    def test_marketplace_json_symlink_outside_root_is_refused(self):
        outside, victim = self._move_outside()
        data = json.loads(victim.read_text(encoding="utf-8"))
        data["metadata"]["pluginRoot"] = "./packages"
        victim.write_text(json.dumps(data), encoding="utf-8")
        before = victim.read_text(encoding="utf-8")
        self.mp_json.unlink()
        self.mp_json.symlink_to(victim)
        code, _, err = self.create("demo", "--description", "d")
        self.assertEqual(code, 1, err)
        self.assertIn("--root の外", err)
        # 書く段の失敗で片付けたのではなく、事前確認で止まった
        self.assertIn("marketplace.json を書き換えられない", err)
        self.assertEqual(victim.read_text(encoding="utf-8"), before)
        self.assertEqual(sorted(p.name for p in outside.iterdir()), ["marketplace.json"])
        # 何かを作る前に止まる (書く部品が最後に止めて片付けるのではなく、置き場所の packages/ も作らない)
        self.assertFalse((self.root / "packages").exists())

    def test_claude_plugin_dir_symlink_outside_root_is_refused(self):
        outside, victim = self._move_outside()
        before = victim.read_text(encoding="utf-8")
        claude_plugin = self.root / ".claude-plugin"
        self.mp_json.unlink()
        claude_plugin.rmdir()
        claude_plugin.symlink_to(outside, target_is_directory=True)
        code, _, err = self.create("demo", "--description", "d")
        self.assertEqual(code, 1, err)
        self.assertIn("--root の外", err)
        self.assertEqual(victim.read_text(encoding="utf-8"), before)
        self.assertEqual(sorted(p.name for p in outside.iterdir()), ["marketplace.json"])
        self.assertFalse((self.root / "plugins" / "demo").exists())

    def test_marketplace_json_symlink_inside_root_updates_target(self):
        real = self.root / "manifests" / "marketplace.json"
        real.parent.mkdir()
        real.write_text(self.mp_json.read_text(encoding="utf-8"), encoding="utf-8")
        self.mp_json.unlink()
        self.mp_json.symlink_to(real)
        code, _, err = self.create("demo", "--description", "d")
        self.assertEqual(code, 0, err)
        self.assertTrue(self.mp_json.is_symlink())
        self.assertEqual([p["name"] for p in _load(real)["plugins"]], ["demo"])

    def test_skip_marketplace_update(self):
        before = self.mp_json.read_text(encoding="utf-8")
        code, out, err = self.create("p", "--description", "d", "--skip-marketplace-update")
        self.assertEqual(code, 0, err)
        self.assertEqual(self.mp_json.read_text(encoding="utf-8"), before)

    def test_refusals_leave_nothing(self):
        before = self.mp_json.read_text(encoding="utf-8")
        cases = [
            (("cc-plugin-kit", "--description", "d"), "予約"),
            (("claude-x", "--description", "d"), "Anthropic 自身の plugin と見間違える"),
            (("my-claude-notes", "--description", "d"), "Anthropic 自身の plugin と見間違える"),
            (("Bad", "--description", "d"), "kebab-case"),
            (("p", "--description", "  "), "空"),
        ]
        for argv, needle in cases:
            with self.subTest(argv=argv):
                code, _, err = self.create(*argv)
                self.assertEqual(code, 1)
                self.assertIn(needle, err)
        self.assertEqual(self.mp_json.read_text(encoding="utf-8"), before)
        self.assertEqual(list((self.root / "plugins").iterdir()), [])

    def test_duplicate_entry_and_existing_dir(self):
        self.assertEqual(self.create("p", "--description", "d")[0], 0)
        code, _, err = self.create("p", "--description", "d")
        self.assertEqual(code, 1)
        self.assertIn("既にある", err)
        (self.root / "plugins" / "q").mkdir()
        code, _, err = self.create("q", "--description", "d")
        self.assertEqual(code, 1)
        self.assertIn("既に在る", err)

    def test_missing_or_broken_marketplace(self):
        code, _, err = _run(new_plugin, "p", "--description", "d", "--root", str(self.root / "nowhere"))
        self.assertEqual(code, 1)
        self.assertIn("marketplace.json が無い", err)
        self.mp_json.write_text("{broken", encoding="utf-8")
        code, _, err = self.create("p", "--description", "d")
        self.assertEqual(code, 1)
        self.assertIn("JSON として読めない", err)

    def test_author_required_when_owner_missing(self):
        self.mp_json.write_text(json.dumps({"name": "m", "plugins": []}), encoding="utf-8")
        code, _, err = self.create("p", "--description", "d")
        self.assertEqual(code, 1)
        self.assertIn("--author", err)
        code, _, err = self.create("p", "--description", "d", "--author", "Someone")
        self.assertEqual(code, 0, err)


if __name__ == "__main__":
    unittest.main()
