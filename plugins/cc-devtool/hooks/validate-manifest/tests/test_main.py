"""validate-manifest hook: 対象の判定・何も出さない場合・additionalContext の中身。

hook の本体を import して subprocess.run / shutil.which を差し替える試験と、偽の claude を PATH に置いて
`python3 <hook dir>` で起動する試験 (hooks.json と同じ起動の形) の 2 段で確かめる。
"""
from __future__ import annotations

import importlib.util
import io
import json
import os
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

_HOOK_DIR = Path(__file__).resolve().parent.parent
_ENTRY = _HOOK_DIR / "__main__.py"

WARNING_WITH_DIRECTORY_CHECKS = """Validating plugin manifest: /fx/p/.claude-plugin/plugin.json

⚠ Found 1 warning:

  ❯ bogus: Unknown field 'bogus'. Claude Code ignores it at load time.

Plugin directory checks for /fx/p. The plugin directory is the catalog that plugins are submitted to; this is a subset of what it runs.

✘ Found 1 problem the plugin directory refuses a submission for:

  ❯ README.md: README missing (README_MISSING).

⚠ Found 1 plugin directory warning:

  ❯ .claude-plugin/plugin.json icon: No icon (ICON_MISSING).

These plugin directory checks do not change the result below.

The directory also runs a safety scan and a policy review that this command does not.

✔ Validation passed with warnings
"""

OK_WITH_DIRECTORY_CHECKS = """Validating plugin manifest: /fx/p/.claude-plugin/plugin.json

Plugin directory checks for /fx/p. The plugin directory is the catalog that plugins are submitted to; this is a subset of what it runs.

⚠ Found 1 plugin directory warning:

  ❯ .claude-plugin/plugin.json icon: No icon (ICON_MISSING).

These plugin directory checks do not change the result below.

✔ Validation passed
"""

ERROR_OUTPUT = """Validating marketplace manifest: /fx/.claude-plugin/marketplace.json

✘ Found 1 error:

  ❯ owner: Invalid input: expected object, received undefined

✘ Validation failed
"""


def _load_hook():
    spec = importlib.util.spec_from_file_location("validate_manifest_hook", _ENTRY)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class HookUnitTest(unittest.TestCase):
    def setUp(self):
        self.hook = _load_hook()
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.plugin = self.tmp / "p"
        (self.plugin / ".claude-plugin").mkdir(parents=True)
        self.manifest = self.plugin / ".claude-plugin" / "plugin.json"
        self.manifest.write_text("{}", encoding="utf-8")

    def tearDown(self):
        self._tmp.cleanup()

    def payload(self, file_path, cwd=None, tool="Edit"):
        data = {"tool_name": tool, "tool_input": {"file_path": str(file_path)}}
        if cwd is not None:
            data["cwd"] = str(cwd)
        return data

    def run_hook(self, payload, output="", returncode=0, which="/usr/bin/claude", side_effect=None):
        proc = subprocess.CompletedProcess(args=[], returncode=returncode, stdout=output, stderr="")
        with mock.patch.object(self.hook.shutil, "which", return_value=which), mock.patch.object(
            self.hook.subprocess, "run", return_value=proc, side_effect=side_effect
        ) as run:
            result = self.hook.run(payload)
        return result, run

    def context(self, result):
        data = json.loads(result)
        self.assertEqual(data["hookSpecificOutput"]["hookEventName"], "PostToolUse")
        self.assertNotIn("decision", data)
        return data["hookSpecificOutput"]["additionalContext"]

    def test_non_target_paths_are_silent_and_do_not_run_claude(self):
        for path in (
            self.tmp / "README.md",
            self.tmp / "plugin.json",  # .claude-plugin の外
            self.plugin / ".claude-plugin" / "other.json",
            self.tmp / "x" / ".claude-plugin" / "plugin.json",  # 親ディレクトリが無い
        ):
            with self.subTest(path=path):
                result, run = self.run_hook(self.payload(path))
                self.assertIsNone(result)
                run.assert_not_called()
        for payload in ({}, {"tool_input": "x"}, {"tool_input": {"file_path": 3}}, {"tool_input": {"file_path": ".claude-plugin/plugin.json"}}):
            with self.subTest(payload=payload):
                result, run = self.run_hook(payload)
                self.assertIsNone(result)
                run.assert_not_called()

    def test_missing_claude_is_silent(self):
        result, run = self.run_hook(self.payload(self.manifest), which=None)
        self.assertIsNone(result)
        run.assert_not_called()

    def test_validates_parent_of_claude_plugin_dir(self):
        _, run = self.run_hook(self.payload(self.manifest), output="✔ Validation passed\n")
        args = run.call_args.args[0]
        self.assertEqual(args[1:3], ["plugin", "validate"])
        self.assertEqual(Path(args[3]), self.plugin)
        self.assertEqual(run.call_args.kwargs["timeout"], self.hook.VALIDATE_TIMEOUT)
        self.assertIs(run.call_args.kwargs["stdin"], subprocess.DEVNULL)
        self.assertNotIn("shell", run.call_args.kwargs)

    def test_validate_runs_without_telemetry_and_nonessential_traffic(self):
        # 自動で走る validate は外へ接続しない設定で起動する。利用者の他の環境変数は引き継ぐ
        with mock.patch.dict(os.environ, {"CC_DEVTOOL_SENTINEL": "kept", "DISABLE_TELEMETRY": "0"}):
            _, run = self.run_hook(self.payload(self.manifest), output="✔ Validation passed\n")
        env = run.call_args.kwargs.get("env")
        self.assertIsNotNone(env)
        self.assertEqual(env.get("DISABLE_TELEMETRY"), "1")
        self.assertEqual(env.get("CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC"), "1")
        self.assertEqual(env.get("CC_DEVTOOL_SENTINEL"), "kept")

    def test_relative_which_result_is_run_as_absolute(self):
        # PATH に "." があると which は "./claude" を返す。cwd=root で起動すると root の中の ./claude が走る
        _, run = self.run_hook(self.payload(self.manifest), output="✔ Validation passed\n", which="./claude")
        self.assertTrue(Path(run.call_args.args[0][0]).is_absolute(), run.call_args.args[0][0])

    def test_unexpected_exception_is_silent(self):
        # 3.11 / 3.12 の Path.is_dir() は EACCES で PermissionError を投げる。main が拾って何も出さずに exit 0
        stdin = io.TextIOWrapper(io.BytesIO(json.dumps(self.payload(self.manifest)).encode("utf-8")), encoding="utf-8")
        out = io.TextIOWrapper(io.BytesIO(), encoding="utf-8")
        with mock.patch.object(self.hook, "target_dir", side_effect=PermissionError(13, "denied")), mock.patch.object(
            self.hook.sys, "stdin", stdin
        ), mock.patch.object(self.hook.sys, "stdout", out):
            try:
                code = self.hook.main()
            except Exception as exc:  # noqa: BLE001
                self.fail(f"main が例外を投げた: {exc!r}")
        out.flush()
        self.assertEqual(code, 0)
        self.assertEqual(out.buffer.getvalue(), b"")

    def test_unreadable_directory_is_silent(self):
        # root.is_dir() の OSError は target_dir の中で拾い、validate を起動しない
        with mock.patch.object(self.hook.Path, "is_dir", side_effect=PermissionError(13, "denied")):
            try:
                result, run = self.run_hook(self.payload(self.manifest))
            except OSError as exc:
                self.fail(f"target_dir が OSError を拾わなかった: {exc!r}")
        self.assertIsNone(result)
        run.assert_not_called()

    def test_relative_path_resolves_against_cwd(self):
        _, run = self.run_hook(self.payload("p/.claude-plugin/plugin.json", cwd=self.tmp), output="✔ Validation passed\n")
        self.assertEqual(Path(run.call_args.args[0][3]), self.plugin)

    def test_marketplace_json_is_a_target(self):
        mp = self.tmp / ".claude-plugin" / "marketplace.json"
        mp.parent.mkdir()
        mp.write_text("{}", encoding="utf-8")
        _, run = self.run_hook(self.payload(mp), output="✔ Validation passed\n")
        self.assertEqual(Path(run.call_args.args[0][3]), self.tmp)

    def test_success_is_silent_even_with_directory_warnings(self):
        result, _ = self.run_hook(self.payload(self.manifest), output=OK_WITH_DIRECTORY_CHECKS)
        self.assertIsNone(result)

    def test_warning_reports_without_directory_checks(self):
        result, _ = self.run_hook(self.payload(self.manifest), output=WARNING_WITH_DIRECTORY_CHECKS)
        ctx = self.context(result)
        self.assertIn("warning を出した", ctx)
        self.assertIn("Unknown field 'bogus'", ctx)
        self.assertIn("✔ Validation passed with warnings", ctx)
        for dropped in ("Plugin directory checks", "README_MISSING", "ICON_MISSING", "safety scan"):
            self.assertNotIn(dropped, ctx)

    def test_error_reports(self):
        result, _ = self.run_hook(self.payload(self.manifest), output=ERROR_OUTPUT, returncode=1)
        ctx = self.context(result)
        self.assertIn("error を出した (exit 1)", ctx)
        self.assertIn("owner: Invalid input", ctx)

    def test_timeout_and_os_errors_are_silent(self):
        for exc in (subprocess.TimeoutExpired(cmd="claude", timeout=1), OSError("boom")):
            with self.subTest(exc=type(exc).__name__):
                result, _ = self.run_hook(self.payload(self.manifest), side_effect=exc)
                self.assertIsNone(result)

    def test_long_output_is_truncated(self):
        long = "⚠ Found 1 warning:\n" + "\n".join(f"  ❯ k{i}: {'x' * 80}" for i in range(200)) + "\n✔ Validation passed with warnings\n"
        result, _ = self.run_hook(self.payload(self.manifest), output=long)
        ctx = self.context(result)
        self.assertLess(len(ctx), self.hook.MAX_OUTPUT_CHARS + 500)
        self.assertIn("以降を省略", ctx)


@unittest.skipIf(os.name == "nt", "偽の claude は shebang で動かす")
class HookProcessTest(unittest.TestCase):
    """hooks.json と同じ `python3 <hook dir>` の形で起動する。"""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.bin = self.tmp / "bin"
        self.bin.mkdir()
        fake = self.bin / "claude"
        fake.write_text(
            # 本物の claude と同じく、ロケールによらず UTF-8 の bytes を出す
            f"#!{sys.executable}\nimport os, sys\nsys.stdout.buffer.write(open(os.environ['FAKE_OUT'], 'rb').read())\n"
            "sys.exit(int(os.environ.get('FAKE_EXIT', '0')))\n",
            encoding="utf-8",
        )
        fake.chmod(fake.stat().st_mode | stat.S_IXUSR)
        self.out_file = self.tmp / "out.txt"
        self.manifest = self.tmp / "p" / ".claude-plugin" / "plugin.json"
        self.manifest.parent.mkdir(parents=True)
        self.manifest.write_text("{}", encoding="utf-8")

    def tearDown(self):
        self._tmp.cleanup()

    def run_hook(self, stdin: str, output: str = "", code: int = 0, with_claude: bool = True, extra_env: dict | None = None, path_prefix: str = "", cwd=None):
        self.out_file.write_text(output, encoding="utf-8")
        path = os.environ.get("PATH", "")
        path = os.pathsep.join(p for p in path.split(os.pathsep) if p and os.path.isabs(p) and not (Path(p) / "claude").exists())
        if with_claude:
            path = f"{self.bin}{os.pathsep}{path}"
        path = path_prefix + path
        env = {**os.environ, "PATH": path, "FAKE_OUT": str(self.out_file), "FAKE_EXIT": str(code), **(extra_env or {})}
        return subprocess.run([sys.executable, str(_HOOK_DIR)], input=stdin, env=env, capture_output=True, text=True, encoding="utf-8", timeout=60, cwd=cwd)

    def envelope(self, path):
        # Claude Code の stdin と同じく、非 ASCII をエスケープしない (\uXXXX にすると stdin の文字コードを試せない)
        return json.dumps({"hook_event_name": "PostToolUse", "tool_name": "Write", "tool_input": {"file_path": str(path)}}, ensure_ascii=False)

    def test_warning_end_to_end(self):
        r = self.run_hook(self.envelope(self.manifest), WARNING_WITH_DIRECTORY_CHECKS)
        self.assertEqual(r.returncode, 0, r.stderr)
        ctx = json.loads(r.stdout)["hookSpecificOutput"]["additionalContext"]
        self.assertIn("Unknown field 'bogus'", ctx)
        self.assertNotIn("ICON_MISSING", ctx)

    def test_claude_in_relative_path_entries_is_never_run(self):
        # PATH の先頭が "." や空の要素で、hook の cwd = 編集された marketplace の中に claude が置かれていても、
        # それは走らせず、PATH の絶対パスの要素にある claude を使う
        root = self.manifest.parent.parent
        marker = self.tmp / "decoy-ran"
        decoy = root / "claude"
        decoy.write_text(f"#!{sys.executable}\nopen({str(marker)!r}, 'w').close()\n", encoding="utf-8")
        decoy.chmod(decoy.stat().st_mode | stat.S_IXUSR)
        for prefix in (f".{os.pathsep}", os.pathsep):
            with self.subTest(prefix=prefix):
                r = self.run_hook(self.envelope(self.manifest), WARNING_WITH_DIRECTORY_CHECKS, path_prefix=prefix, cwd=str(root))
                self.assertEqual(r.returncode, 0, r.stderr)
                self.assertFalse(marker.exists(), "root の中の claude が走った")
                self.assertIn("Unknown field 'bogus'", r.stdout)
        # 絶対パスの要素に claude が無ければ、相対の要素に在っても何もしない
        r = self.run_hook(self.envelope(self.manifest), WARNING_WITH_DIRECTORY_CHECKS, with_claude=False, path_prefix=f".{os.pathsep}", cwd=str(root))
        self.assertEqual((r.returncode, r.stdout), (0, ""))
        self.assertFalse(marker.exists(), "root の中の claude が走った")

    def test_non_utf8_locale_still_reports(self):
        # stdin / stdout は UTF-8 の bytes で読み書きする。ロケールの文字コードで書くと、日本語の通知が
        # UnicodeEncodeError になり黙って消える。日本語を含むパスも読めるようにする
        manifest = self.tmp / "日本語" / ".claude-plugin" / "plugin.json"
        manifest.parent.mkdir(parents=True)
        manifest.write_text("{}", encoding="utf-8")
        for extra in ({"PYTHONIOENCODING": "ascii"}, {"PYTHONIOENCODING": "latin-1", "LC_ALL": "C"}):
            with self.subTest(extra=extra):
                r = self.run_hook(self.envelope(manifest), WARNING_WITH_DIRECTORY_CHECKS, extra_env=extra)
                self.assertEqual(r.returncode, 0, r.stderr)
                self.assertNotEqual(r.stdout, "", "通知が黙って消えた")
                ctx = json.loads(r.stdout)["hookSpecificOutput"]["additionalContext"]
                self.assertIn("日本語", ctx)
                self.assertIn("Unknown field 'bogus'", ctx)

    def test_silent_cases(self):
        cases = [
            (self.envelope(self.manifest), OK_WITH_DIRECTORY_CHECKS, 0, True),
            (self.envelope(self.manifest), WARNING_WITH_DIRECTORY_CHECKS, 0, False),  # claude が無い
            (self.envelope(self.tmp / "README.md"), WARNING_WITH_DIRECTORY_CHECKS, 0, True),
            ("not json", "", 0, True),
            ("[]", "", 0, True),
            ("", "", 0, True),
        ]
        for stdin, output, code, with_claude in cases:
            with self.subTest(stdin=stdin[:40], with_claude=with_claude):
                r = self.run_hook(stdin, output, code, with_claude)
                self.assertEqual(r.returncode, 0, r.stderr)
                self.assertEqual(r.stdout, "")
                self.assertEqual(r.stderr, "")


if __name__ == "__main__":
    unittest.main()
