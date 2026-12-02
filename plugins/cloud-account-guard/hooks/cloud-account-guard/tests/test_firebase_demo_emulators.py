"""`demo-` で始まる project を指す emulator の起動 (`firebase emulators:start` / `emulators:exec`) も照合する (characterization)。

demo project は emulator 専用だが、hook は emulators:* を書き込み扱いで照合する。期待値を登録した世界では期待値と違う
project として deny、ディレクトリ単位の固定のある世界でも固定と違う `--project` として deny になる。照合の外に出す形は、
`watch` (引数を空白でつないでシェルに渡すので、`--project` の値の区切りの後ろが走る) や `xargs -I` (語の一部を標準入力の
値に置き換えるので、hook が読む `--project` の値は走る値と限らない) で素通しを作りやすいので、その形も今の判定のまま固定する。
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

from core.dispatcher import dispatch  # noqa: E402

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

DEMO_FORMS = [
    # 正しい起動
    "firebase emulators:start --project demo-x",
    "firebase emulators:exec --project demo-x 'npm test'",
    # watch は引数を空白でつないでシェルに渡す (aws も走る)
    "watch firebase emulators:start --project 'demo-x;aws s3 rm s3://b/k'",
    # xargs -I は語の一部も置き換える (project は real になる)
    "echo real | xargs -I demo-x firebase emulators:start --project demo-x",
]


def _decision(result):
    if result is None:
        return "allow"
    out = result["hookSpecificOutput"]
    return out.get("permissionDecision") or "warn"


class DemoEmulatorWorldTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.project_dir = self.tmp / "repo"
        (self.project_dir / ".git").mkdir(parents=True)
        (self.project_dir / "firebase.json").write_text("{}", encoding="utf-8")
        cache_tmp = self.tmp / "cache"
        cache_tmp.mkdir()
        patcher = mock.patch.dict(
            os.environ, {"CLAUDE_PROJECT_DIR": str(self.project_dir), "TMPDIR": str(cache_tmp)}
        )
        patcher.start()
        self.addCleanup(patcher.stop)

    def _world(self, world: str, accounts=None) -> None:
        d = self.project_dir / ".claude" / "cloud-account-guard"
        if accounts is None:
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
                return _decision(dispatch(command, str(self.project_dir)))
            except Exception as e:  # noqa: BLE001
                self.fail(f"例外: {e!r}")

    def test_demo_project_emulators_are_verified_in_every_world(self):
        for world in WORLDS:
            self._world(world)
            for command in DEMO_FORMS:
                with self.subTest(world=world, command=command):
                    self.assertEqual(self._dispatch(command), "deny")

    def test_demo_project_in_the_expected_values_passes(self):
        """README の既知の制限の避け方: firebase の期待値 (object 形式) に demo の project を足すと、その project を
        指すコマンドは通る。ほかの demo の project と、値に区切りのある形は止まったまま。"""
        accounts = {"firebase": {"default": "real-proj", "emulator": "demo-x"}}
        for world in ("registered", "pinned"):
            self._world(world, accounts)
            for command in (
                "firebase emulators:start --project demo-x",
                "firebase emulators:exec --project demo-x 'npm test'",
                "firebase -P demo-x emulators:start --only firestore",
            ):
                with self.subTest(world=world, command=command):
                    self.assertEqual(self._dispatch(command), "allow")
            for command in (
                "firebase emulators:start --project demo-y",
                "watch firebase emulators:start --project 'demo-x;aws s3 rm s3://b/k'",
            ):
                with self.subTest(world=world, command=command):
                    self.assertEqual(self._dispatch(command), "deny")


if __name__ == "__main__":
    unittest.main()
