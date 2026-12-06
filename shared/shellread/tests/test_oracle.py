"""実シェルの記録 (oracle/records.jsonl) との照合。シェルは起動しないので、どの OS の CI でも走る。

確かめること:

- 記録が、いまのコーパスを走らせたものである (hash)
- 性質 1〜3 の違反が 0 件で、特別な文法の無い行に印が無い
- 「全部に印を付けて通す」になっていない (印の無い行の割合・木が対応した起動の割合の下限)
- 検査が空でない: わざと間違えた読みと、読みに入れた変異が、検査に落ちる
"""
from __future__ import annotations

import os
import sys
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
for _p in (ROOT, os.path.join(ROOT, "oracle")):
    if _p not in sys.path:
        sys.path.insert(0, _p)
import check  # noqa: E402
import corpus  # noqa: E402
import records  # noqa: E402
import shellread as sr  # noqa: E402
from shellread import _parse  # noqa: E402


def healthy(summary) -> list[str]:
    """合格でない理由の一覧 (空なら合格)。"""
    why = []
    if summary["violations"]:
        why.append(f"性質 1〜3 の違反 {len(summary['violations'])} 件")
    if summary["plain_marked"]:
        why.append(f"特別な文法の無い行に印 {len(summary['plain_marked'])} 件")
    if summary["extra"]:
        why.append(f"走ると読んだが起動されなかったコマンド {len(summary['extra'])} 件")
    for shell in records.SHELL_KEYS:
        n = summary["checked"][shell]
        if n and summary["unmarked"][shell] / n < 0.40:
            why.append(f"{shell}: 印の無い行が 40% 未満")
        launches = summary["launches"][shell]
        if launches and summary["matched"][shell] / launches < 0.98:
            why.append(f"{shell}: 木が対応した起動が 98% 未満")
    return why


class Records(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = corpus.rows()
        cls.meta, cls.results = records.load()
        cls.summary = check.run(cls.rows, cls.results)

    def test_record_belongs_to_this_corpus(self):
        self.assertEqual(self.meta["corpus_sha256"], corpus.digest(self.rows),
                         "コーパスを変えたら記録を作り直す (macOS で oracle/shellside.py record)")
        self.assertEqual(self.meta["rows"], len(self.rows))
        self.assertTrue(self.meta["bash"].startswith("3.2."), self.meta)
        self.assertTrue(self.meta["zsh"], self.meta)

    def test_ids_are_unique_and_every_row_has_a_record(self):
        ids = [r["id"] for r in self.rows]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertEqual(set(ids), set(self.results))

    def test_corpus_has_every_origin(self):
        origins = {r["origin"] for r in self.rows}
        self.assertEqual(origins, {"grid", "seed", "cag"})
        self.assertGreater(len(self.rows), 15000)

    def test_properties_hold(self):
        s = self.summary
        self.assertEqual(s["violations"][:5], [], check.report(s, 5))
        self.assertEqual(s["plain_marked"][:5], [])

    def test_nothing_read_as_running_fails_to_run(self):
        # 補助の性質 4。条件で走らないコマンドは対象に入れていないので、ここに出るのは読みすぎ
        self.assertEqual(self.summary["extra"][:5], [])

    def test_the_check_is_not_vacuous(self):
        s = self.summary
        self.assertEqual(healthy(s), [])
        self.assertGreater(s["plain_rows"], 300)
        self.assertLess(s["refused"], 60)
        for shell in records.SHELL_KEYS:
            self.assertEqual(s["timeout"][shell], 0)
            self.assertGreater(s["checked"][shell], 15000)
            self.assertGreater(s["launches"][shell], 20000)
        # 読みが止まったのにシェルは走らせた行 (印に頼って通している行) の上限
        gave_up = {shell: sum(n for (sh, a, b), n in s["syntax"].items()
                              if sh == shell and a == "読み=止まる" and b == "シェル=通る")
                   for shell in records.SHELL_KEYS}
        self.assertLess(gave_up["bash"], 55, gave_up)
        self.assertLess(gave_up["zsh"], 345, gave_up)


def result(*runs):
    return {"runs": [[name, list(argv), ".", {}] for name, *argv in runs], "rc": 0, "syn": False, "err": False}


class WrongReadingsAreCaught(unittest.TestCase):
    """検査に、わざと間違えた読みを渡す。"""

    def violations(self, cmd, shell, res, reading_of=None):
        reading = sr.read(reading_of if reading_of is not None else cmd, check.DIALECT[shell])
        return [(p, name) for p, name, _argv in check.check_row(cmd, shell, res, reading)["violations"]]

    def test_correct_reading_passes(self):
        res = result(("qa", "x"), ("qb", "y z"))
        got = check.check_row('qa x; qb "y z"', "bash", res)
        self.assertEqual((got["violations"], got["matched"], got["extra"]), ([], 2, []))

    def test_property_1_missed_command(self):
        res = result(("qa", "x"), ("qb", "y"))
        self.assertEqual(self.violations("qa x; qb y", "bash", res, reading_of="qa x"), [(1, "qb")])

    def test_property_2_wrong_static_words(self):
        res = result(("qa", "x"), ("qb", "y"))
        self.assertEqual(self.violations("qa x; qb y", "zsh", res, reading_of="qa x; qb z"), [(2, "qb")])
        # 区切りを引用符の中のものとして読み違えた形
        res = result(("qa", "x; qb y"))
        self.assertEqual(self.violations("qa 'x; qb y'", "bash", res, reading_of="qa x; qb y"), [(2, "qa")])

    def test_property_3_launch_from_text_read_as_not_executed(self):
        res = result(("qa", "x", "; qb y"), ("qb", "y"))
        self.assertEqual(self.violations("qa x '; qb y'", "bash", res), [(3, "qb")])
        res = result(("qa", "x"), ("qb", "y"))
        self.assertEqual(self.violations("qa x # qb y", "zsh", res), [(3, "qb")])
        self.assertEqual(self.violations("qa x <<'E'\nqb y\nE", "bash", res), [(3, "qb")])

    def test_dynamic_words_match_any_number_of_arguments(self):
        for argv in (("x",), ("x", "p"), ("x", "p", "q")):
            self.assertEqual(self.violations("qa x $V", "bash", result(("qa", *argv))), [])
        self.assertEqual(self.violations("qa x $V", "bash", result(("qa", "y"))), [(2, "qa")])
        self.assertEqual(self.violations("$V x", "bash", result(("qz", "x"))), [])

    def test_unread_range_explains_a_launch_only_when_the_name_is_inside(self):
        got = check.check_row("qa x; for i (1) qb", "zsh", result(("qa", "x"), ("qb",), ("qc",)))
        self.assertEqual([(w, n) for w, n, _a in got["excused"]], [(sr.UNPARSED, "qb")])
        self.assertEqual([(p, n) for p, n, _a in got["violations"]], [(1, "qc")])

    def test_eval_is_reread_and_modifiers_are_stripped(self):
        self.assertEqual(self.violations("eval 'qa x; qb'", "bash", result(("qa", "x"), ("qb",))), [])
        self.assertEqual(self.violations("eval 'qa x'", "bash", result(("qc",))), [(1, "qc")])
        self.assertEqual(self.violations("command -p qa x; exec qb", "bash", result(("qa", "x"), ("qb",))), [])
        self.assertEqual(self.violations("builtin command qa", "zsh", result(("qa",))), [])
        self.assertEqual(self.violations("noglob qa *", "zsh", result(("qa", "*"))), [])
        self.assertEqual(self.violations("noglob qa", "bash", result(("qa",))), [(1, "qa")])

    def test_property_4_reports_a_command_that_did_not_run(self):
        got = check.check_row("qa x; qb y", "bash", result(("qa", "x")))
        self.assertEqual(got["extra"], [("qb", "y")])
        # 条件の付いた位置は対象外
        got = check.check_row("qa x || qb y", "bash", result(("qa", "x")))
        self.assertEqual(got["extra"], [])


def _blanks_without_comments(self):
    s = self.s
    while self.i < self.n:
        c = s[self.i]
        if c == " " or c == "\t":
            self.i += 1
        elif c == "\\" and self.i + 1 < self.n and s[self.i + 1] == "\n":
            self.i += 2
        else:
            return


def _heredocs_as_code(self):
    self.heredocs = []


def _op_without_and(self):
    op = _ORIGINAL_OP(self)
    return "&" if op == "&&" else op


_ORIGINAL_OP = _parse.Parser._op


class MutatedReaderIsCaught(unittest.TestCase):
    """読みに変異を入れて記録と照合し、検査が落ちることを確かめる (検査が空でないことの確認)。"""

    @classmethod
    def setUpClass(cls):
        cls.rows = corpus.grid()[::4] + corpus.seeds()
        _meta, cls.results = records.load()

    def run_with(self, name, replacement):
        with mock.patch.object(_parse.Parser, name, replacement):
            return check.run(self.rows, self.results)

    def test_unmutated_sample_is_clean(self):
        s = check.run(self.rows, self.results)
        self.assertEqual((s["violations"], s["plain_marked"], s["extra"]), ([], [], []))

    def test_comments_read_as_words(self):
        s = self.run_with("_blanks", _blanks_without_comments)
        self.assertGreater(len(s["violations"]), 20)

    def test_heredoc_bodies_read_as_code(self):
        s = self.run_with("_read_heredocs", _heredocs_as_code)
        self.assertGreater(len(s["violations"]) + len(s["extra"]), 20)

    def test_and_operator_not_recognized(self):
        s = self.run_with("_op", _op_without_and)
        self.assertTrue(healthy(s))
        self.assertGreater(len(s["plain_marked"]), 5)


if __name__ == "__main__":
    unittest.main()
