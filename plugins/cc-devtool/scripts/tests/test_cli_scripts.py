"""validate_all.py / list_plugins.py / probe_cli_spec.py。claude は偽物 (呼び出しを記録して決まった出力を返す) に差し替える。"""
from __future__ import annotations

import json
import os
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import probe_cli_spec
from tests import _samples

_SCRIPTS = Path(__file__).resolve().parent.parent

# 引数のパスの最後の要素ごとに、出力と終了コードを FAKE_CLAUDE_TABLE (JSON) から引く。
# 表に無いパスは FAKE_CLAUDE_DEFAULT を返す。
_FAKE_CLAUDE = """#!{python}
import json, os, sys
with open(os.environ["FAKE_CLAUDE_LOG"], "a", encoding="utf-8") as f:
    f.write(json.dumps(sys.argv[1:]) + "\\n")
if sys.argv[1:] == ["--version"]:
    print("9.9.9 (Claude Code)")
    sys.exit(0)
table = json.loads(os.environ.get("FAKE_CLAUDE_TABLE", "{{}}"))
key = os.path.basename(sys.argv[-1].rstrip("/"))
out, code = table.get(key, [os.environ.get("FAKE_CLAUDE_DEFAULT", ""), 0])
sys.stdout.write(out)
sys.exit(code)
"""


# (script, 引数, 壊れた marketplace.json で期待する終了コード)。validate_all は marketplace の validate だけは走らせるので、
# 偽の claude が OK を返す限り 0
_BROKEN_JSON_CASES = (
    ("validate_all.py", (), 0),
    ("list_plugins.py", (), 2),
    ("new_plugin.py", ("demo", "--description", "d"), 1),
)


@unittest.skipIf(os.name == "nt", "偽の claude は shebang で動かす")
class CliScriptTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        bin_dir = self.tmp / "bin"
        bin_dir.mkdir()
        fake = bin_dir / "claude"
        fake.write_text(_FAKE_CLAUDE.format(python=sys.executable), encoding="utf-8")
        fake.chmod(fake.stat().st_mode | stat.S_IXUSR)
        self.log = self.tmp / "claude.log"
        self.env = {**os.environ, "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}", "FAKE_CLAUDE_LOG": str(self.log)}
        self.root = self.tmp / "mp"
        self._write(self.root / ".claude-plugin" / "marketplace.json", {
            "name": "mp",
            "owner": {"name": "o"},
            "metadata": {"description": "d"},
            "plugins": [
                {"name": "good", "source": "./plugins/good", "description": "g", "keywords": ["a"]},
                {"name": "warn", "source": "./plugins/warn", "description": "entry 側", "version": "0.2.0"},
                {"name": "remote", "source": {"source": "github", "repo": "o/r"}, "description": "r"},
                {"name": "missing", "source": "./plugins/missing", "description": "m"},
            ],
        })
        self._write(self.root / "plugins" / "good" / ".claude-plugin" / "plugin.json", {"name": "good", "version": "0.1.0", "description": "g", "keywords": ["a"]})
        self._write(self.root / "plugins" / "warn" / ".claude-plugin" / "plugin.json", {"name": "warn", "version": "0.1.0", "description": "plugin 側"})
        self._write(self.root / "plugins" / "orphan" / ".claude-plugin" / "plugin.json", {"name": "orphan", "version": "0.1.0"})

    def tearDown(self):
        self._tmp.cleanup()

    @staticmethod
    def _write(path: Path, data) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data), encoding="utf-8")

    def run_script(self, name: str, *args: str, table=None, default="", path_without_claude=False, timeout=120):
        env = dict(self.env)
        env["FAKE_CLAUDE_TABLE"] = json.dumps(table or {})
        env["FAKE_CLAUDE_DEFAULT"] = default
        if path_without_claude:
            env["PATH"] = os.pathsep.join(p for p in env["PATH"].split(os.pathsep) if not (Path(p) / "claude").exists())
        return subprocess.run(
            [sys.executable, str(_SCRIPTS / name), *args],
            env=env, capture_output=True, text=True, encoding="utf-8", timeout=timeout,
        )

    def calls(self):
        if not self.log.exists():
            return []
        return [json.loads(line) for line in self.log.read_text(encoding="utf-8").splitlines()]

    # --- 壊れた入力で traceback を出さない ---

    @unittest.skipIf(not hasattr(os, "geteuid") or os.geteuid() == 0, "権限を奪う (root では効かない)")
    def test_validate_all_survives_unreadable_plugin_dirs(self):
        # 読めない plugins/ や、中の検索できないディレクトリでも traceback を出さず、marketplace の validate は走らせる
        locked = self.root / "plugins" / "locked"
        locked.mkdir()
        for target in (locked, self.root / "plugins"):
            with self.subTest(target=target.name):
                if self.log.exists():
                    self.log.unlink()
                target.chmod(0)
                try:
                    r = self.run_script("validate_all.py", "--root", str(self.root), table={"mp": [_samples.MARKETPLACE_OK, 0]})
                finally:
                    target.chmod(0o755)
                self.assertNotIn("Traceback", r.stderr)
                self.assertIn("mp", [Path(c[-1]).name for c in self.calls()])

    def test_deeply_nested_marketplace_json_is_not_a_traceback(self):
        # json.loads は深い入れ子で ValueError でなく RecursionError を投げる
        mp_json = self.root / ".claude-plugin" / "marketplace.json"
        mp_json.write_text('{"name": "mp", "x": ' + "[" * 200000 + "]" * 200000 + "}", encoding="utf-8")
        for script, args, code in _BROKEN_JSON_CASES:
            with self.subTest(script=script):
                r = self.run_script(script, *args, "--root", str(self.root), table={"mp": [_samples.MARKETPLACE_OK, 0]})
                self.assertNotIn("Traceback", r.stderr)
                self.assertEqual(r.returncode, code, r.stderr)
        self.assertFalse((self.root / "plugins" / "demo").exists())

    @unittest.skipIf(not hasattr(os, "geteuid") or os.geteuid() == 0, "権限を奪う (root では効かない)")
    def test_unreadable_marketplace_json_is_not_a_traceback(self):
        mp_json = self.root / ".claude-plugin" / "marketplace.json"
        mp_json.chmod(0)
        try:
            for script, args, code in _BROKEN_JSON_CASES:
                with self.subTest(script=script):
                    r = self.run_script(script, *args, "--root", str(self.root), table={"mp": [_samples.MARKETPLACE_OK, 0]})
                    self.assertNotIn("Traceback", r.stderr)
                    self.assertEqual(r.returncode, code, r.stderr)
        finally:
            mp_json.chmod(0o644)
        self.assertFalse((self.root / "plugins" / "demo").exists())

    # --- validate_all.py ---

    def test_validate_all_reports_levels_and_notes(self):
        table = {
            "mp": [_samples.MARKETPLACE_OK, 0],
            "good": [_samples.PLUGIN_OK_WITH_DIRECTORY_WARNING, 0],
            "warn": [_samples.PLUGIN_WARNING_WITH_DIRECTORY_CHECKS, 0],
        }
        r = self.run_script("validate_all.py", "--root", str(self.root), table=table)
        self.assertEqual(r.returncode, 0, r.stderr)
        out = r.stdout
        self.assertIn("== ✓ marketplace", out)
        self.assertIn("== ✓ plugin good", out)
        self.assertIn("== ⚠ plugin warn", out)
        self.assertIn("Unknown field 'bogus'", out)
        self.assertNotIn("ICON_MISSING", out)
        self.assertIn("remote: source が github なので対象外", out)
        self.assertIn("missing: source のディレクトリが無い", out)
        self.assertIn("orphan: plugin.json はあるが marketplace.json に entry が無い", out)
        self.assertTrue(out.rstrip().endswith("OK: 3 件 (ok 2 / warning 1 / error 0)"))
        validated = [c[-1] for c in self.calls()]
        self.assertEqual([Path(p).name for p in validated], ["mp", "good", "warn"])
        self.assertTrue(all(c[:2] == ["plugin", "validate"] for c in self.calls()))

    def test_validate_all_strict_and_error(self):
        table = {"warn": [_samples.PLUGIN_WARNING_WITH_DIRECTORY_CHECKS, 0]}
        r = self.run_script("validate_all.py", "--root", str(self.root), "--strict", table=table, default=_samples.MARKETPLACE_OK)
        self.assertEqual(r.returncode, 1)
        self.assertIn("FAIL:", r.stdout)
        table = {"good": [_samples.PLUGIN_ERROR, 1]}
        r = self.run_script("validate_all.py", "--root", str(self.root), table=table, default=_samples.MARKETPLACE_OK)
        self.assertEqual(r.returncode, 1)
        self.assertIn("== ✘ plugin good", r.stdout)
        self.assertIn("Plugin name cannot contain spaces", r.stdout)

    def test_validate_all_keep_directory_checks(self):
        table = {"good": [_samples.PLUGIN_OK_WITH_DIRECTORY_WARNING, 0]}
        r = self.run_script("validate_all.py", "--root", str(self.root), "--keep-directory-checks", table=table, default=_samples.MARKETPLACE_OK)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("ICON_MISSING", r.stdout)
        self.assertIn("== ✓ plugin good", r.stdout)

    def test_validate_all_preconditions(self):
        r = self.run_script("validate_all.py", "--root", str(self.root), path_without_claude=True)
        self.assertEqual(r.returncode, 2)
        self.assertIn("claude コマンドが PATH に無い", r.stderr)
        r = self.run_script("validate_all.py", "--root", str(self.tmp / "nowhere"))
        self.assertEqual(r.returncode, 2)
        self.assertIn("marketplace.json が無い", r.stderr)

    # --- list_plugins.py ---

    def test_list_plugins(self):
        r = self.run_script("list_plugins.py", "--root", str(self.root))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("[mp] 4 plugins", r.stdout)
        self.assertIn("entry にも version (0.2.0) がある", r.stdout)
        self.assertIn("description が entry と plugin.json で違う", r.stdout)
        self.assertIn("source が相対パスでない", r.stdout)
        self.assertIn("plugin.json を読めない", r.stdout)
        self.assertEqual(self.calls(), [])

    def test_list_plugins_survives_broken_entries(self):
        self._write(self.root / ".claude-plugin" / "marketplace.json", {
            "name": ["not", "a", "string"],
            "plugins": [
                {"name": None, "source": "./plugins/good"},
                {"name": ["a"], "source": "./plugins/good", "description": {"x": 1}},
                {"name": {"k": "v"}},
                {"name": "no-source"},
                {"name": "num-source", "source": 3},
                "not-an-object",
                {"name": "good", "source": "./plugins/good", "description": "g", "keywords": ["a"]},
            ],
        })
        r = self.run_script("list_plugins.py", "--root", str(self.root))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertNotIn("Traceback", r.stderr)
        self.assertIn("name が文字列でない", r.stdout)
        self.assertIn("source が無い", r.stdout)
        self.assertIn("object でない entry", r.stdout)
        self.assertIn("good", r.stdout)
        r = self.run_script("list_plugins.py", "--root", str(self.root), "--json")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(len(json.loads(r.stdout)["plugins"]), 7)

    def test_list_plugins_plugins_not_a_list(self):
        self._write(self.root / ".claude-plugin" / "marketplace.json", {"name": "mp", "plugins": {"a": 1}})
        r = self.run_script("list_plugins.py", "--root", str(self.root))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("plugins が配列でない", r.stdout)

    def test_validate_all_broken_marketplace_json(self):
        (self.root / ".claude-plugin" / "marketplace.json").write_text("{broken", encoding="utf-8")
        r = self.run_script("validate_all.py", "--root", str(self.root), table={"mp": [_samples.PLUGIN_ERROR, 1]})
        self.assertEqual(r.returncode, 1)
        self.assertIn("JSON として読めない", r.stdout)
        self.assertEqual([Path(c[-1]).name for c in self.calls()], ["mp"])

    def test_validate_all_survives_malformed_entries(self):
        # 壊れた marketplace.json でも traceback を出さず、marketplace の validate だけは走らせる
        cases = [
            ({"name": "mp", "plugins": 5}, "plugins が配列でない"),
            ({"name": "mp", "plugins": True}, "plugins が配列でない"),
            ({"name": "mp", "plugins": [{"name": "nul", "source": "./a\u0000b"}]}, "source のパスを解決できない"),
            ({"name": "mp", "metadata": {"pluginRoot": "a\u0000"}, "plugins": [{"name": "p", "source": "p"}]}, "source のパスを解決できない"),
        ]
        for data, needle in cases:
            with self.subTest(needle=needle, data=str(data)[:60]):
                if self.log.exists():
                    self.log.unlink()
                self._write(self.root / ".claude-plugin" / "marketplace.json", data)
                r = self.run_script("validate_all.py", "--root", str(self.root), table={"mp": [_samples.MARKETPLACE_OK, 0]})
                self.assertNotIn("Traceback", r.stderr)
                self.assertIn(needle, r.stdout)
                self.assertEqual(r.returncode, 0, r.stderr)
                self.assertEqual([Path(c[-1]).name for c in self.calls()], ["mp"])

    @unittest.skipIf(not hasattr(os, "mkfifo"), "FIFO を作る")
    def test_fifo_manifests_do_not_hang(self):
        # FIFO を開くと書き手を待ち続ける。読む前に通常のファイルかを確かめる
        good_pj = self.root / "plugins" / "good" / ".claude-plugin" / "plugin.json"
        good_pj.unlink()
        os.mkfifo(good_pj)
        try:
            r = self.run_script("list_plugins.py", "--root", str(self.root), "--json", timeout=15)
        except subprocess.TimeoutExpired:
            self.fail("plugin.json の FIFO で止まった")
        self.assertEqual(r.returncode, 0, r.stderr)
        good = next(p for p in json.loads(r.stdout)["plugins"] if p["name"] == "good")
        self.assertTrue(any("plugin.json" in i for i in good["issues"]), good)
        mp_json = self.root / ".claude-plugin" / "marketplace.json"
        mp_json.unlink()
        os.mkfifo(mp_json)
        for script in ("list_plugins.py", "validate_all.py", "new_plugin.py"):
            with self.subTest(script=script):
                args = ("demo", "--description", "d") if script == "new_plugin.py" else ()
                try:
                    r = self.run_script(script, *args, "--root", str(self.root), timeout=15)
                except subprocess.TimeoutExpired:
                    self.fail(f"{script} が marketplace.json の FIFO で止まった")
                self.assertIn(r.returncode, (1, 2), r.stderr)
                self.assertNotIn("Traceback", r.stderr)

    def test_list_plugins_json(self):
        r = self.run_script("list_plugins.py", "--root", str(self.root), "--json")
        data = json.loads(r.stdout)
        good = next(p for p in data["plugins"] if p["name"] == "good")
        self.assertEqual(good["version"], "0.1.0")
        self.assertEqual(good["issues"], [])

    # --- probe_cli_spec.py ---

    def test_probe_runs_every_scenario_and_cleans_up(self):
        warning = (
            "Validating marketplace manifest: X\n\n⚠ Found 1 warning:\n\n"
            "  ❯ bogusTop: Unknown field 'bogusTop'. Claude Code ignores it at load time.\n\n"
            "✔ Validation passed with warnings\n"
        )
        r = self.run_script("probe_cli_spec.py", "--json", default=warning)
        self.assertEqual(r.returncode, 0, r.stderr)
        data = json.loads(r.stdout)
        self.assertEqual(data["claude_version"], "9.9.9 (Claude Code)")
        names = [res["name"] for res in data["results"]]
        self.assertEqual(names, [s["name"] for s in probe_cli_spec._scenarios()])
        unknown = next(res for res in data["results"] if res["name"] == "unknown-keys")
        self.assertEqual(unknown["level"], "warning")
        self.assertEqual(unknown["keys"]["bogusTop"][0]["message"], "Unknown field 'bogusTop'. Claude Code ignores it at load time.")
        fixture_dirs = {Path(c[-1]).parent for c in self.calls() if c[:2] == ["plugin", "validate"]}
        self.assertEqual(len(fixture_dirs), 1)
        self.assertFalse(next(iter(fixture_dirs)).exists(), "一時ディレクトリが残っている")

    def test_probe_text_output_and_missing_claude(self):
        r = self.run_script("probe_cli_spec.py", default=_samples.MARKETPLACE_OK)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("[known-keys]", r.stdout)
        self.assertIn("何も出ない: $schema", r.stdout)
        self.assertIn("validate が何も言わないことは、その設定が実行時に効く根拠にならない", r.stdout)
        r = self.run_script("probe_cli_spec.py", path_without_claude=True)
        self.assertEqual(r.returncode, 2)


class ProbeScenarioTest(unittest.TestCase):
    def test_fixtures_are_what_the_names_say(self):
        scenarios = {s["name"]: s for s in probe_cli_spec._scenarios()}
        mismatch = scenarios["version-mismatch"]
        self.assertNotEqual(mismatch["marketplace"]["plugins"][0]["version"], mismatch["plugin"]["version"])
        equal = scenarios["version-equal"]
        self.assertEqual(equal["marketplace"]["plugins"][0]["version"], equal["plugin"]["version"])
        self.assertNotIn("version", scenarios["version-entry-only"]["plugin"])
        self.assertEqual(scenarios["reserved-inline"]["marketplace"]["name"], "inline")
        known = scenarios["known-keys"]["marketplace"]
        for key in probe_cli_spec.KNOWN_TOP:
            self.assertIn(key, known)
        for key in probe_cli_spec.KNOWN_ENTRY:
            self.assertIn(key, known["plugins"][0])

    def test_key_status_matches_subpaths_only(self):
        findings = [
            {"level": "warning", "path": "plugins[0].engines.claude-code", "message": "m"},
            {"level": "warning", "path": "plugins[0].enginesX", "message": "m"},
        ]
        self.assertEqual(len(probe_cli_spec._key_status("plugins[0].engines", findings)), 1)


if __name__ == "__main__":
    unittest.main()
