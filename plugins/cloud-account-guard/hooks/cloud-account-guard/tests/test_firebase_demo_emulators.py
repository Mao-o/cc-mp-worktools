"""v0.36.14: `demo-` で始まる project を指す emulator の起動 (`firebase emulators:start`) は照合の外。

demo project は emulator 専用で、firebase-tools は実在の project の資源に触れない。0.36.13 までは emulators:* が tier の表に
無く書き込み扱いで、期待値を登録した世界では `--project demo-x` が期待値と違うので deny、ディレクトリ単位の固定のある世界でも
0.36.6 から deny だった (固定と違う `--project` を固定とみなさない)。

照合する側に残すもの: `--project` の値を `.firebaserc` の alias として解決した project が `demo-` で始まらない形、値を静的に
読めない形、`emulators:start` でない形 (`deploy --project demo-x` / `emulators:exec` など)、起動したリポジトリの外。
`emulators:exec` は demo- でも照合する: hook の分解は exec のスクリプトの中身を候補にせず、スクリプトの語は xargs が後ろに
足す語や置き換える語にもなる (候補の文字列から見分けられない)。
`--project` の値 (と alias の解決先) が project ID の形 (英小文字・数字・`-`) でない形も照合する: watch は引数を空白でつないで
シェルに渡すので、値の区切りの後ろが走る。xargs を含む行も照合する: xargs -I / -J は語の一部も標準入力の値に置き換える。
"""
from __future__ import annotations

import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import _testutil  # noqa: F401

from core import dispatcher  # noqa: E402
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
    "cd sub && firebase emulators:start --project demo-x",
    "firebase emulators:start --project demo-x > emu.log 2>&1",
    "firebase emulators:start --project demo-1-2",
    # 語の一部に xargs を含むだけ (語としての xargs ではない)
    "firebase emulators:start --project demo-xargs",
]
# 照合する側に残す形 (0.36.13 と同じく、どの世界でも deny)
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
    # `emulators:exec` は demo- でも照合する。スクリプトがその行に書かれた形
    "firebase emulators:exec --project demo-x 'npm test'",
    "firebase emulators:exec 'npm run test:rules' --project demo-x",
    "firebase --project demo-x emulators:exec \"pnpm vitest run\"",
    "firebase emulators:exec --project demo-x -- 'npm test'",
    "firebase emulators:exec --project demo-x 'aws s3 rm s3://b/k'",
    'firebase emulators:exec --project demo-x "$CMD"',
    # スクリプトの語が行に無い・xargs が後ろに足す語や置き換える語がスクリプトになる形
    "firebase emulators:exec --project demo-x",
    "printf 'aws s3 rm s3://b/k' | xargs -0 firebase emulators:exec --project demo-x",
    "xargs firebase emulators:exec --only firestore --project demo-x < cmds.txt",
    "xargs -a cmds.txt firebase emulators:exec -P demo-x --import ./seed 2>&1",
    "printf 'firestore\\0aws s3 rm s3://b/k' | xargs -0 firebase emulators:exec --only --project demo-x",
    "cat cmds.txt | xargs -I X firebase emulators:exec --project demo-x X",
    # 作業ディレクトリを変える wrapper の中 (どの project root か決められない)
    "sudo -D sub firebase emulators:start --project demo-x",
] + [
    # 値が project ID の形 (英小文字・数字・`-`) でない。watch は引数を空白でつないで `sh -c` に渡すので、区切りの後ろが走る
    prefix + "firebase emulators:start --project " + value
    for prefix in ("", "watch ")
    for value in (
        "'demo-x;aws s3 rm s3://b/k'", "'demo-x && aws s3 rm s3://b/k'", "'demo-x|aws s3 rm s3://b/k'",
        "'demo-x\naws s3 rm s3://b/k'", "demo-x\\;aws\\ s3\\ rm\\ s3://b/k", "'demo-x '", "'demo-x*'", "'demo-x>log'",
        "demo-x~", "demo-X", "demo-x/..",
    )
] + [
    "watch firebase emulators:start -P 'demo-x;aws s3 rm s3://b/k'",
    "watch firebase --project='demo-x;aws s3 rm s3://b/k' emulators:start",
    # xargs を含む行。xargs -I / -J は語の一部も標準入力の値に置き換える (project は real になる)
    "echo real | xargs -I demo-x firebase emulators:start --project demo-x",
    "echo real | xargs -Idemo-x firebase emulators:start -Pdemo-x",
    "echo real | xargs --replace=demo-x firebase --project demo-x emulators:start",
    "echo real | xargs -J demo-x firebase emulators:start --project demo-x",
    "echo real | xargs -0 -I demo-x firebase emulators:start --project demo-x",
    "xargs -a ids.txt -I demo-x firebase emulators:start --project demo-x",
    "echo real | xargs -I demo-x npx firebase-tools emulators:start --project demo-x",
    "echo real | /usr/bin/xargs -I demo-x firebase emulators:start --project demo-x",
    "echo real | \\xargs -I demo-x firebase emulators:start --project demo-x",
    "echo real | sudo xargs -I demo-x firebase emulators:start --project demo-x",
    "echo real | timeout 5 xargs -I demo-x firebase emulators:start --project demo-x",
    "echo real | (xargs -I demo-x firebase emulators:start --project demo-x)",
    "watch 'echo real | xargs -I demo-x firebase emulators:start --project demo-x'",
    # 別のセグメントの xargs でも照合する (どの候補の前置きかは見ない。止めすぎは許す)
    "echo a | xargs echo; firebase emulators:start --project demo-x",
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

    def test_alias_name_and_target_must_be_project_ids(self):
        """書いた値 (alias の名前) と解決先の両方が project ID の形のときだけ外す。"""
        # `//` を含む `.firebaserc` は確かめられない側 (`_read_firebaserc` が None) に倒れるので、値に `//` を書かない
        self._rc(self.project_dir, json.dumps({"projects": {
            "local;aws s3 rm b": "demo-local", "upper": "demo-X", "semi": "demo-x;aws s3 rm b",
            "local": "demo-local"}}))
        for world in WORLDS:
            self._world(world)
            for command in (
                "watch firebase emulators:start --project 'local;aws s3 rm b'",
                "firebase emulators:start --project upper",
                "watch firebase emulators:start --project semi",
            ):
                with self.subTest(world=world, command=command):
                    self.assertEqual(self._dispatch(command), "deny")
            with self.subTest(world=world):
                self.assertEqual(self._dispatch("watch firebase emulators:start --project local"), "allow")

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
                # 同じ target が起動側と sub の両方で走りうる (どれか 1 つのディレクトリで demo- でなければ照合する)
                self.assertEqual(self._dispatch(
                    "firebase emulators:start --project demo-x; cd sub && firebase emulators:start --project demo-x"),
                    "deny")
                self.assertEqual(self._dispatch("cd sub || true; firebase emulators:start --project demo-x"), "deny")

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
    def test_only_emulators_start(self):
        """照合の外に出すのは `emulators:start` だけ (`emulators:exec` と、名前が続く形は照合する)。"""
        with tempfile.TemporaryDirectory() as d:
            ctx = {"project": "demo-x"}
            self.assertTrue(firebase.is_demo_emulator("firebase emulators:start --project demo-x", ctx, d))
            self.assertTrue(firebase.is_demo_emulator("firebase emulators:start", ctx, d))
            for candidate in (
                "firebase emulators:exec --project demo-x 'npm test'",
                "firebase emulators:exec 'npm test'",
                "firebase emulators:start:x --project demo-x",
                "firebase emulators:export ./d --project demo-x",
            ):
                with self.subTest(candidate=candidate):
                    self.assertFalse(firebase.is_demo_emulator(candidate, ctx, d))

    def test_project_must_be_a_project_id(self):
        """値も alias の解決先も、英小文字・数字・`-` だけで書かれた demo- の project のときだけ True。"""
        with tempfile.TemporaryDirectory() as d:
            start = "firebase emulators:start"
            for project in ("demo-x", "demo-1-2", "demo-"):
                with self.subTest(project=project):
                    self.assertTrue(firebase.is_demo_emulator(start, {"project": project}, d))
            for project in (
                "demo-x;aws s3 rm s3://b/k", "demo-x $(aws s3 rm s3://b/k)", "demo-x\naws", "demo-X", "demo-x/..",
                "demo-x ", " demo-x", "demo-x\t", "demo-x'", "demo_x", "", "xdemo-x", "demo",
            ):
                with self.subTest(project=project):
                    self.assertFalse(firebase.is_demo_emulator(start, {"project": project}, d))

    def test_mentions_xargs(self):
        for command in (
            "echo real | xargs -I demo-x firebase emulators:start --project demo-x", "/usr/bin/xargs firebase",
            "\\xargs firebase", "sudo xargs firebase", "a|xargs firebase", "(xargs firebase)", "xargs",
            # 引用符・`\` で区切った綴りもシェルは xargs にする
            "xa''rgs firebase", "'xargs' firebase", '"xargs" firebase', "x\\args firebase",
        ):
            with self.subTest(command=command):
                self.assertTrue(dispatcher._mentions_xargs(command))
        for command in (
            "firebase emulators:start --project demo-xargs", "gxargs firebase", "xargs2 firebase", "xargs_x",
            "firebase emulators:start --project demo-x", "a.xargs", "xargs.sh",
        ):
            with self.subTest(command=command):
                self.assertFalse(dispatcher._mentions_xargs(command))

    def test_undecidable_directories_and_errors_are_verified(self):
        svc = mock.Mock()
        svc.is_demo_emulator = mock.Mock(return_value=True)
        cands = [("c", "c")]
        self.assertTrue(dispatcher._demo_emulators(svc, cands, {}, {"/d"}, "c"))
        for directories in (None, set(), {None}, {"/d", None}):
            with self.subTest(directories=directories):
                self.assertFalse(dispatcher._demo_emulators(svc, cands, {}, directories, "c"))
        # xargs を含む行 (どの候補の前置きかは見ない)
        self.assertFalse(dispatcher._demo_emulators(svc, cands, {}, {"/d"}, "echo a | xargs -I c c"))
        svc.is_demo_emulator = mock.Mock(side_effect=OSError("x"))
        self.assertFalse(dispatcher._demo_emulators(svc, cands, {}, {"/d"}, "c"))
        self.assertFalse(dispatcher._demo_emulators(object(), cands, {}, {"/d"}, "c"))


if __name__ == "__main__":
    unittest.main()
