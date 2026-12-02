"""v0.36.13: `demo-` で始まる project を指す emulator の起動 (`firebase emulators:start` / `emulators:exec`) は照合の外。

demo project は emulator 専用で、firebase-tools は実在の project の資源に触れない。0.36.12 までは emulators:* が tier の表に
無く書き込み扱いで、期待値を登録した世界では `--project demo-x` が期待値と違うので deny、ディレクトリ単位の固定のある世界でも
0.36.6 から deny だった (固定と違う `--project` を固定とみなさない)。

照合する側に残すもの: `--project` の値を `.firebaserc` の alias として解決した project が `demo-` で始まらない形、値を静的に
読めない形、emulator の起動でない形 (`deploy --project demo-x` など)、`emulators:exec` の後ろの語に照合する CLI 名か、中の
シェルが読む語を決められない文字がある形 (hook の分解は exec のスクリプトの中身を候補にしない)、起動したリポジトリの外。
"""
from __future__ import annotations

import json
import os
import re
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import _testutil  # noqa: F401

from core import command_parser, dispatcher  # noqa: E402
from core.dispatcher import dispatch  # noqa: E402
from services import firebase  # noqa: E402

_ISOLATION = None
_ISOLATION_ROOT = None


def setUpModule():
    global _ISOLATION, _ISOLATION_ROOT
    _ISOLATION_ROOT = tempfile.mkdtemp()
    _ISOLATION = _testutil.start_isolation(Path(_ISOLATION_ROOT))


def tearDownModule():
    if _ISOLATION is not None:
        _ISOLATION.stop()
    if _ISOLATION_ROOT is not None:
        shutil.rmtree(_ISOLATION_ROOT, ignore_errors=True)


# 世界: 期待値を登録 (registered) / 未登録 + `firebase use` の記録 (pinned) / 期待値のファイルが無い + 記録 (nofile) /
# 未登録で記録も無い (unregistered)
WORLDS = ("registered", "pinned", "nofile", "unregistered")

DEMO = [
    "firebase emulators:start --project demo-x",
    "firebase emulators:start -P demo-x",
    "firebase emulators:start -Pdemo-x",
    "firebase emulators:start --project=demo-x --only firestore,auth",
    "firebase --project demo-x emulators:start",
    "firebase -P demo-x --non-interactive emulators:start --import ./seed --export-on-exit",
    "npx firebase-tools emulators:start --project demo-x",
    "firebase emulators:start --project real --project demo-x",
    "firebase emulators:exec --project demo-x 'npm test'",
    "firebase emulators:exec 'npm run test:rules' --project demo-x",
    "firebase emulators:exec --only firestore --project demo-x 'npm run thigh ghosts'",
    "firebase --project demo-x emulators:exec \"pnpm vitest run\"",
    "cd sub && firebase emulators:start --project demo-x",
    "firebase emulators:start --project demo-x > emu.log 2>&1",
]
# 照合する側に残す形 (0.36.12 と同じく、どの世界でも deny)
STAYS = [
    # demo- でない project・値を静的に読めない・project の無い形・最後の値が demo- でない
    "firebase emulators:start --project real",
    "firebase emulators:start --project demo-x --project real",
    "firebase emulators:start --project xdemo-x",
    # 短い option の結合形 (`-jP real` は -j -P real)
    "firebase emulators:start --project demo-x -jP real",
    # emulator の起動でない
    "firebase deploy --project demo-x",
    "firebase emulators:export ./dump --project demo-x",
    "firebase --project demo-x deploy",
    "firebase emulators:start --project demo-x && firebase deploy --project demo-x",
    # exec の後ろの語に照合する CLI 名 (中のシェルが起動する)
    "firebase emulators:exec --project demo-x 'aws s3 rm s3://b/k'",
    "firebase emulators:exec --project demo-x 'firebase deploy --project prod'",
    "firebase emulators:exec --project demo-x 'npx firebase-tools deploy'",
    "firebase emulators:exec --project demo-x 'gcloud run deploy x'",
    "firebase emulators:exec --project demo-x 'kubectl apply -f x.yaml'",
    "firebase emulators:exec --project demo-x 'gh pr create'",
    "firebase emulators:exec --project demo-x 'wrangler deploy'",
    "firebase emulators:exec --project demo-x 'cf push'",
    "firebase emulators:exec --project demo-x './bin/aws-sync'",
    # exec の後ろの語に、中のシェルが読む語を決められない文字
    'firebase emulators:exec --project demo-x "$CMD"',
    "firebase emulators:exec --project demo-x 'echo `x`'",
    "firebase emulators:exec --project demo-x \"aw''s s3 ls\"",
    "firebase emulators:exec --project demo-x 'aw\"\"s s3 ls'",
    "firebase emulators:exec --project demo-x 'a\\ws s3 ls'",
    "firebase emulators:exec --project demo-x 'a* s3 ls'",
    "firebase emulators:exec --project demo-x 'a?s s3 ls'",
    "firebase emulators:exec --project demo-x '[a]ws s3 ls'",
    "firebase emulators:exec --project demo-x 'a{w,}s s3 ls'",
    # 作業ディレクトリを変える wrapper の中 (どの project root か決められない)
    "sudo -D sub firebase emulators:start --project demo-x",
]
# 照合する側に残す形のうち、固定のある世界では 0.36.12 も固定で通していた形 (値を静的に読めない `--project` は固定のまま)
STAYS_UNPINNED = [
    "firebase emulators:start --project $P",
    'firebase emulators:start --project "$P"',
]
UNPINNED_WORLDS = ("registered", "unregistered")


def _decision(result):
    if result is None:
        return "allow"
    out = result["hookSpecificOutput"]
    return out.get("permissionDecision") or "warn"


class _Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.project_dir = self.tmp / "repo"
        (self.project_dir / ".git").mkdir(parents=True)
        (self.project_dir / "sub").mkdir()
        (self.project_dir / "firebase.json").write_text("{}", encoding="utf-8")
        self.other_dir = self.tmp / "other"
        (self.other_dir / ".git").mkdir(parents=True)
        cache_tmp = self.tmp / "cache"
        cache_tmp.mkdir()
        patcher = mock.patch.dict(
            os.environ, {"CLAUDE_PROJECT_DIR": str(self.project_dir), "TMPDIR": str(cache_tmp)}
        )
        patcher.start()
        self.addCleanup(patcher.stop)

    def _world(self, world: str) -> None:
        d = self.project_dir / ".claude" / "cloud-account-guard"
        accounts = {"registered": {"firebase": "real-proj"}, "pinned": {"github": "me"},
                    "unregistered": {"github": "me"}}.get(world)
        if accounts is not None:
            d.mkdir(parents=True, exist_ok=True)
            (d / "accounts.local.json").write_text(json.dumps(accounts), encoding="utf-8")
        elif d.exists():
            shutil.rmtree(d)
        store = Path(os.environ["XDG_CONFIG_HOME"]) / "configstore"
        store.mkdir(parents=True, exist_ok=True)
        records = {str(self.project_dir): "my-proj"} if world in ("pinned", "nofile") else {}
        (store / "firebase-tools.json").write_text(json.dumps({"activeProjects": records}), encoding="utf-8")

    def _dispatch(self, command: str) -> str:
        # CLI は起動しない (`--project` の無い形の照合は configstore と `.firebaserc` から現在値を読む)
        with mock.patch("subprocess.run", side_effect=FileNotFoundError("CLI は起動しない")):
            try:
                return _decision(dispatch(command.replace("{OTHER}", str(self.other_dir)), str(self.project_dir)))
            except Exception as e:  # noqa: BLE001
                self.fail(f"例外: {e!r}")


class DemoEmulatorWorldTests(_Base):
    def test_demo_emulators_are_allowed_in_every_world(self):
        for world in WORLDS:
            self._world(world)
            for command in DEMO:
                with self.subTest(world=world, command=command):
                    self.assertEqual(self._dispatch(command), "allow")

    def test_other_forms_stay_denied_in_every_world(self):
        for world in WORLDS:
            self._world(world)
            for command in STAYS + (STAYS_UNPINNED if world in UNPINNED_WORLDS else []):
                with self.subTest(world=world, command=command):
                    self.assertEqual(self._dispatch(command), "deny")

    def test_the_outside_check_still_comes_first(self):
        """起動したリポジトリの外で走る emulator は、demo- でも今までどおり外の deny。"""
        for world in WORLDS:
            self._world(world)
            with self.subTest(world=world):
                result = None
                with mock.patch("subprocess.run", side_effect=FileNotFoundError):
                    result = dispatch(f"cd {self.other_dir} && firebase emulators:start --project demo-x",
                                      str(self.project_dir))
                self.assertEqual(_decision(result), "deny")
                self.assertIn("起動したリポジトリ", result["hookSpecificOutput"]["permissionDecisionReason"])


class AliasResolutionTests(_Base):
    """`--project` の値は、project root の `.firebaserc` の alias として解決してから demo- を見る (firebase-tools と同じ)。"""

    def _rc(self, root: Path, text: str) -> None:
        (root / ".firebaserc").write_text(text, encoding="utf-8")

    def test_alias_to_a_real_project_is_verified(self):
        self._rc(self.project_dir, json.dumps({"projects": {"demo-x": "real-proj-2"}}))
        for world in WORLDS:
            self._world(world)
            with self.subTest(world=world):
                self.assertEqual(self._dispatch("firebase emulators:start --project demo-x"), "deny")

    def test_alias_to_a_demo_project_is_allowed(self):
        self._rc(self.project_dir, json.dumps({"projects": {"local": "demo-local"}}))
        for world in WORLDS:
            self._world(world)
            with self.subTest(world=world):
                self.assertEqual(self._dispatch("firebase emulators:start --project local"), "allow")
                self.assertEqual(self._dispatch("firebase emulators:start --project real"), "deny")

    def test_unconfirmed_firebaserc_is_verified(self):
        """固定のある世界は、確かめられない `.firebaserc` でも 0.36.12 と同じく固定のまま (`is_pinned`) なので外す。"""
        self._rc(self.project_dir, '{"projects": {"default": "p"}} // comment')
        for world in UNPINNED_WORLDS:
            self._world(world)
            with self.subTest(world=world):
                self.assertEqual(self._dispatch("firebase emulators:start --project demo-x"), "deny")

    def test_every_directory_the_target_runs_in(self):
        """`cd sub` の先の project root (sub の firebase.json) の alias で解決する。"""
        sub = self.project_dir / "sub"
        (sub / "firebase.json").write_text("{}", encoding="utf-8")
        self._rc(sub, json.dumps({"projects": {"demo-x": "real-proj-2"}}))
        for world in WORLDS:
            self._world(world)
            with self.subTest(world=world):
                self.assertEqual(self._dispatch("cd sub && firebase emulators:start --project demo-x"), "deny")
                self.assertEqual(self._dispatch("firebase emulators:start --project demo-x"), "allow")

    def test_config_moves_the_project_root(self):
        sub = self.project_dir / "sub"
        (sub / "firebase.json").write_text("{}", encoding="utf-8")
        self._rc(sub, json.dumps({"projects": {"demo-x": "real-proj-2"}}))
        for world in WORLDS:
            self._world(world)
            with self.subTest(world=world):
                self.assertEqual(
                    self._dispatch("firebase emulators:start --project demo-x --config sub/firebase.json"), "deny")
                self.assertEqual(
                    self._dispatch("firebase emulators:start --project demo-x --config missing/firebase.json"), "deny")
                self.assertEqual(
                    self._dispatch("firebase emulators:start --project demo-x --config firebase.json"), "allow")


class UnitTests(unittest.TestCase):
    def test_exec_cli_names_match_the_parser(self):
        """`emulators:exec` の後ろで見る CLI 名は、parser の CLI 名 (照合する CLI と照合しない CLI) と同じ。"""
        m = re.search(r"\(\?:([a-z|]+)\)", firebase._EXEC_SCRIPT_CLI_RE.pattern)
        self.assertIsNotNone(m)
        self.assertEqual(set(m.group(1).split("|")), set(command_parser._BIN_RUNNER_NAMES))

    def test_unbalanced_quote_is_verified(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertTrue(firebase.is_demo_emulator(
                "firebase emulators:exec --project demo-x 'npm test'", {"project": "demo-x"}, d))
            self.assertFalse(firebase.is_demo_emulator(
                "firebase emulators:exec --project demo-x 'npm test", {"project": "demo-x"}, d))

    def test_undecidable_directories_and_errors_are_verified(self):
        svc = mock.Mock()
        svc.is_demo_emulator = mock.Mock(return_value=True)
        cands = [("c", "c")]
        self.assertTrue(dispatcher._demo_emulators(svc, cands, {}, {"/d"}))
        for directories in (None, set(), {None}, {"/d", None}):
            with self.subTest(directories=directories):
                self.assertFalse(dispatcher._demo_emulators(svc, cands, {}, directories))
        svc.is_demo_emulator = mock.Mock(side_effect=OSError("x"))
        self.assertFalse(dispatcher._demo_emulators(svc, cands, {}, {"/d"}))
        self.assertFalse(dispatcher._demo_emulators(object(), cands, {}, {"/d"}))


if __name__ == "__main__":
    unittest.main()
