"""読みの契約: 例外を投げない・入力と方言だけで決まる・位置が元の文字列の中にある・標準ライブラリだけ。"""
from __future__ import annotations

import ast
import gc
import os
import random
import sys
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
for _p in (ROOT, os.path.join(ROOT, "oracle")):
    if _p not in sys.path:
        sys.path.insert(0, _p)
import corpus  # noqa: E402
import shellread as sr  # noqa: E402
from shellread import _parse, _read  # noqa: E402

PACKAGE = os.path.join(ROOT, "shellread")
# 特別な文字に偏らせた文字の集まり
ALPHABET = list("ab =~#$\"'`\\(){}[]<>|&;!*?-+:,.\n\t") + ["$(", "${", "<<", "&&", "||", ";;", "EOF", "if ", "fi",
                                                              "then ", "do ", "done", "case ", "esac", "in ", "for ",
                                                              "{ ", "}", "time ", "function ", "<<-", "<<<", "$((",
                                                              "((", "))", "[[ ", "]]", "$'", '$"', "x=", "x=(", "2>"]


def spans_of(reading):
    """木と印に現れる全部の範囲。"""
    out = [(m.span.start, m.span.end) for m in reading.marks]
    out += [(c.start, c.end) for c in reading.comments]

    def part(p):
        out.append((p.span.start, p.span.end))
        for child in p.parts:
            part(child)
        if p.body is not None:
            lst(p.body)

    def word(w):
        out.append((w.span.start, w.span.end))
        for p in w.parts:
            part(p)

    def redirects(rs):
        for r in rs:
            out.append((r.span.start, r.span.end))
            if r.target is not None:
                word(r.target)
            if r.heredoc is not None:
                out.append((r.heredoc.body.start, r.heredoc.body.end))
                for p in r.heredoc.parts:
                    part(p)

    def lst(node):
        for item in node.items:
            out.append((item.span.start, item.span.end))
            for pl in (item.first,) + tuple(x[1] for x in item.rest):
                out.append((pl.span.start, pl.span.end))
                for c in pl.commands:
                    out.append((c.span.start, c.span.end))
                    redirects(c.redirects)
                    for w in c.words:
                        word(w)
                    if isinstance(c, sr.Simple):
                        for a in c.assignments:
                            out.append((a.span.start, a.span.end))
                            if a.value is not None:
                                word(a.value)
                            for w in a.elements:
                                word(w)
                    else:
                        for body in c.body:
                            lst(body)

    lst(reading.tree)
    return out


class NoRaise(unittest.TestCase):
    """内部の入口 (_read._parse) を直接呼ぶ。read の受け皿に隠れる誤りも、ここで例外として見える。"""

    def check(self, cmd):
        for d in sr.DIALECTS:
            try:
                r = _read._parse(cmd, d)
            except Exception as e:  # noqa: BLE001
                self.fail(f"{type(e).__name__}: {e} / {d} / {cmd!r}")
            n = len(cmd)
            for a, b in spans_of(r):
                if not 0 <= a <= b <= n:
                    self.fail(f"範囲が入力の外: ({a}, {b}) / 長さ {n} / {d} / {cmd!r}")
            self.assertEqual(r, _read._parse(cmd, d), cmd)

    def test_random_strings(self):
        rng = random.Random(20261207)
        for _ in range(6000):
            self.check("".join(rng.choice(ALPHABET) for _ in range(rng.randint(0, 40))))

    def test_every_prefix_of_corpus_rows(self):
        rows = [r["cmd"] for r in corpus.grid()[::37] + corpus.seeds()]
        for cmd in rows:
            cmd = cmd[:120]
            for k in range(len(cmd) + 1):
                self.check(cmd[:k])

    def test_corpus_rows_with_one_character_changed(self):
        rng = random.Random(7)
        rows = [r["cmd"] for r in corpus.seeds()]
        for cmd in rows:
            for _ in range(8):
                k = rng.randrange(len(cmd))
                self.check(cmd[:k] + rng.choice(ALPHABET) + cmd[k + 1:])

    def test_long_runs_of_one_unit(self):
        for unit in ("(", "$(", "${x:-", '"', "'", "<<E ", "{", "{ ", "[", "$((", "((", "`", "\\", "x=(", "{a,", "if ",
                     "case x in ", '"$(', "$[", "[[ ", "time ", "! ", "f() ", "a |", "a &&", "$'", "<(", "=("):
            self.check(unit * 3000)


class PublicEntry(unittest.TestCase):
    def test_non_string_and_unknown_dialect(self):
        self.assertEqual(sr.read(None).tree.items, ())
        self.assertEqual(sr.read(b"a").tree.items, ())
        self.assertEqual(sr.read("a |& b", "fish").dialect, sr.BASH32)

    def test_internal_error_becomes_a_mark_not_an_exception(self):
        with mock.patch.object(_parse.Parser, "run", side_effect=ValueError("boom")):
            r = sr.read("a b")
        self.assertEqual([(m.reason, m.span.start, m.span.end) for m in r.marks], [(sr.UNPARSED, 0, 3)])
        self.assertEqual(r.tree.items, ())
        with mock.patch.object(_parse.Parser, "run", side_effect=RecursionError()):
            r = sr.read("a b")
        self.assertEqual([m.reason for m in r.marks], [sr.TOO_DEEP])

    def test_garbage_collector_state_is_put_back(self):
        # 読みの間だけ循環参照の回収を止める。止める前の状態 (動いていた・止まっていた) に戻す
        for was in (True, False):
            (gc.enable if was else gc.disable)()
            try:
                sr.read("a $(b)")
                sr.read_all("a; b |& c")
                with mock.patch.object(_parse.Parser, "run", side_effect=ValueError("boom")):
                    sr.read("a b")
                    sr.read_all("a b")
                self.assertEqual(gc.isenabled(), was)
            finally:
                gc.enable()

    def test_reading_is_the_same_whoever_asks(self):
        a = sr.read("a $(b) <<E\nx\nE", sr.ZSH)
        sr.read("zzz 'unclosed", sr.BASH32)
        self.assertEqual(a, sr.read("a $(b) <<E\nx\nE", sr.ZSH))

    def test_reasons_are_a_closed_set(self):
        seen = set()
        for r in corpus.grid()[::11] + corpus.seeds():
            for d in sr.DIALECTS:
                seen |= {m.reason for rd in (sr.read(r["cmd"], d),) for m in rd.marks}
            seen |= {m.reason for rd in sr.read_all(r["cmd"]) for m in rd.marks}
        self.assertLessEqual(seen, set(sr.REASONS))
        self.assertIn(sr.DIALECT_SPLIT, seen)


class PackageHygiene(unittest.TestCase):
    """コピーして配るパッケージなので、標準ライブラリと相対 import だけを使う。shlex は使わない。"""

    ALLOWED = {"__future__", "re", "dataclasses", "collections.abc", "gc"}

    def test_imports(self):
        files = sorted(f for f in os.listdir(PACKAGE) if f.endswith(".py"))
        self.assertIn("__init__.py", files)
        for fn in files:
            with open(os.path.join(PACKAGE, fn), encoding="utf-8") as f:
                tree = ast.parse(f.read())
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        self.assertIn(alias.name, self.ALLOWED, f"{fn}: import {alias.name}")
                elif isinstance(node, ast.ImportFrom) and node.level == 0:
                    self.assertIn(node.module, self.ALLOWED, f"{fn}: from {node.module}")

    def test_no_module_level_mutable_state(self):
        # グローバルな状態を持たない: モジュール直下の代入は、定数 (大文字か _ で始まる大文字) と __all__ などだけ
        for fn in sorted(f for f in os.listdir(PACKAGE) if f.endswith(".py")):
            with open(os.path.join(PACKAGE, fn), encoding="utf-8") as f:
                tree = ast.parse(f.read())
            for node in tree.body:
                if isinstance(node, ast.Assign):
                    for t in node.targets:
                        name = getattr(t, "id", "")
                        self.assertTrue(name.lstrip("_").isupper() or name.startswith("__"), f"{fn}: {name}")
                self.assertNotIsInstance(node, ast.Global, fn)

    def test_version_is_a_string(self):
        self.assertRegex(sr.__version__, r"^\d+\.\d+\.\d+$")


if __name__ == "__main__":
    unittest.main()
