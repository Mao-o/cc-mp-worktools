"""repo 同梱 / user / 旧パスの patterns が FIFO でも、Stop hook は止まらずに判定を返す (0.36.6)。

0.36.5 までは patterns を ``Path.read_text`` で開いていたので、書き手のいない FIFO だと open が書き手を
待って戻らず、Stop hook が hook timeout で打ち切られていた (打ち切られると block が届かない)。0.36.6 から
は通常のファイルでない tier を読めない tier として警告し、その tier を読まずに他の tier で判定する
(``_shared.patterns._read_patterns_text``。tier ごとの網羅は redact 側の ``test_patterns_nonblocking.py``)。

止まる退行でも suite を止めないよう、hook は別プロセスで timeout を付けて起動する。既定の patterns.txt は
hook の隣に固定されているので、ここでは差し替えない。
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from _testutil import HermeticGitTestCase
from _testutil import init_repo as _init_repo

_ENTRY_PATH = Path(__file__).resolve().parent.parent / "__main__.py"

_TIER_PATHS = {
    "project": ("repo", ".claude/sensitive-files-guardrail/patterns.txt"),
    "user": ("home", ".claude/sensitive-files-guardrail/patterns.local.txt"),
    "legacy": ("home", ".claude/sensitive-files-guard/patterns.local.txt"),
}


@unittest.skipUnless(hasattr(os, "mkfifo"), "FIFO は POSIX のみ")
class TestStopHookWithFifoPatternsTier(HermeticGitTestCase):
    def setUp(self):
        super().setUp()
        self.tmp = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(lambda: shutil.rmtree(self.tmp, ignore_errors=True))
        self.home = self.tmp / "home"
        self.home.mkdir()
        self.repo = self.tmp / "repo"
        self.repo.mkdir()
        _init_repo(str(self.repo))
        (self.repo / ".env").write_text("KEY=v\n")

    def _run_hook(self) -> subprocess.CompletedProcess:
        env = {k: v for k, v in os.environ.items() if k != "CLAUDE_PROJECT_DIR"}
        env.update({
            "HOME": str(self.home), "USERPROFILE": str(self.home),
            "XDG_CONFIG_HOME": str(self.home / ".config"),
        })
        try:
            return subprocess.run(
                [sys.executable, str(_ENTRY_PATH)],
                input=json.dumps({"cwd": str(self.repo)}).encode("utf-8"),
                capture_output=True, env=env, timeout=10,
            )
        except subprocess.TimeoutExpired:
            self.fail("FIFO の patterns で Stop hook が止まった (hook timeout で block が届かない)")

    def _decision(self) -> tuple[str, str]:
        """``(block した reason, stderr)``。block が届かなければ FAIL。"""
        proc = self._run_hook()
        err = proc.stderr.decode("utf-8", "replace")
        self.assertEqual(proc.returncode, 0, msg=err)
        self.assertTrue(proc.stdout, msg=f"stdout が空 = block が届いていない: {err}")
        payload = json.loads(proc.stdout.decode("utf-8"))
        self.assertEqual(payload.get("decision"), "block", msg=proc.stdout)
        return payload.get("reason", ""), err

    def test_without_extra_tiers_is_the_control(self):
        """対照: どの tier も無い世界では block し、読めない tier の警告は出ない。"""
        reason, err = self._decision()
        self.assertIn(".env", reason)
        self.assertNotIn("local_patterns_unavailable", err)

    def test_fifo_tier_is_skipped_with_a_warning(self):
        for tier, (base, rel) in _TIER_PATHS.items():
            with self.subTest(tier):
                path = (self.repo if base == "repo" else self.home) / rel
                path.parent.mkdir(parents=True, exist_ok=True)
                os.mkfifo(path)
                try:
                    reason, err = self._decision()
                finally:
                    path.unlink()
                self.assertIn(".env", reason)
                self.assertIn("local_patterns_unavailable: PatternsNotRegularFileError", err)


if __name__ == "__main__":
    unittest.main()
