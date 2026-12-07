"""記録の道具 (oracle/shellside.py) を実際に動かす。bash 3.2 と zsh が揃う環境 (macOS) でだけ走る。

- コーパスから間引いた行を走らせ直すと、記録ファイルと同じ結果になる (記録が古くなっていない・再現する)
- 背景の起動と、引用符の中に書かれた語の起動も記録に残る
- 一時ディレクトリの外に触れうる行は走らせない
"""
from __future__ import annotations

import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
for _p in (ROOT, os.path.join(ROOT, "oracle")):
    if _p not in sys.path:
        sys.path.insert(0, _p)
import corpus  # noqa: E402
import records  # noqa: E402

try:
    import shellside  # noqa: E402  (fcntl が無い OS では import できない)
    READY = shellside.shells_ready()
except ImportError:
    shellside = None
    READY = False


class RefuseRules(unittest.TestCase):
    """シェルを起動しない部分。どの OS でも走る。"""

    @unittest.skipIf(shellside is None, "記録の道具は POSIX の環境でだけ動く")
    def test_rows_that_could_touch_outside_are_refused(self):
        w = "/tmp/w"
        for cmd in ("qa > /etc/x", "qa /etc/passwd", "cd / && qa", "kill -9 1", "qa >$(qb)", "qa <`qb`"):
            self.assertIsNotNone(shellside.refuse(cmd, w), cmd)
        for cmd in ("qa x; qb", "qa >f 2>/dev/null", "qa ~/x", f"qa {w}/project/a", "qa <(qb) >(qc)", "cd d && qa ./g",
                    f"X={w}/good/k.yaml qa", "qa $(pwd)/x"):
            self.assertIsNone(shellside.refuse(cmd, w), cmd)


@unittest.skipUnless(READY, "bash 3.2 と zsh の両方が要る")
class LiveShells(unittest.TestCase):
    def run_rows(self, rows, files=None):
        got = shellside.record(rows, files if files is not None else corpus.world_files(), workers=4)
        return {rid: {k: records._compact(v) if k != "refuse" else v for k, v in res.items()}
                for rid, res in got.items()}

    def test_sampled_rows_reproduce_the_record(self):
        rows = corpus.rows()[::61]
        _meta, recorded = records.load()
        got = self.run_rows(rows)
        diff = [r["id"] for r in rows if got[r["id"]] != recorded[r["id"]]]
        self.assertEqual(diff, [], "記録と違う行がある (シェルの版が変わったか、道具を変えた。record で作り直す)")

    def test_background_and_quoted_names_are_observed(self):
        rows = [
            {"id": "bg", "cmd": "qa x >/dev/null 2>&1 & qb"},
            {"id": "quoted", "cmd": "eval 'qc y'"},
            {"id": "notrun", "cmd": "qd 'qe z' # qf"},
            {"id": "env", "cmd": "X=1 qg; cd d && qh"},
        ]
        got = self.run_rows(rows, {"project/d/g": "y\n"})
        for shell in records.SHELL_KEYS:
            self.assertEqual([r[:2] for r in got["bg"][shell]["runs"]], [["qa", ["x"]], ["qb", []]])
            self.assertEqual([r[:2] for r in got["quoted"][shell]["runs"]], [["qc", ["y"]]])
            self.assertEqual([r[:2] for r in got["notrun"][shell]["runs"]], [["qd", ["qe z"]]])
            self.assertEqual(got["env"][shell]["runs"], [["qg", [], ".", {"X": "1"}], ["qh", [], "./d", {}]])

    def test_refused_rows_are_recorded_as_refused(self):
        got = self.run_rows([{"id": "r", "cmd": "qa > /etc/x"}, {"id": "s", "cmd": "qa >$(qb)x"}])
        self.assertEqual(got, {"r": {"refuse": "abs-path"}, "s": {"refuse": "redirect-abs-path"}})

    def test_work_directory_is_cleaned_between_rows(self):
        with tempfile.TemporaryDirectory() as tmp:
            world = shellside.World(tmp, shellside.vocabulary(["qa"]), {"project/keep": "x\n"})
            shellside.run_row(world, {"id": "a", "cmd": "qa >made; mkdir sub 2>/dev/null; qa >sub2"})
            world.reset()
            self.assertEqual(sorted(os.listdir(world.project)), ["keep"])


if __name__ == "__main__":
    unittest.main()
