"""読みにかかる時間: 入力の長さに対してほぼ線形で、hook の制限時間に収まる。

時間を測るテストなので、RUN_TIMING_TESTS=1 のときだけ走る (scripts/test-all.sh と CI は立てる)。

合否の線: plugin が受け付ける最も長い入力 (sensitive-files-guardrail の 64KB) での最悪の時間が、最も短い
hook の timeout (同じ plugin の 2 秒) に収まること。ここでは、意地悪な形 (同じ要素の繰り返しで、先読みや
入れ子を最大にする) を 64KB にして、1 回の読みが 2 秒より十分短いことを確かめる。実測値は README にある。
"""
from __future__ import annotations

import os
import sys
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
import shellread as sr  # noqa: E402

timing_test = unittest.skipUnless(os.environ.get("RUN_TIMING_TESTS") == "1", "時間を測るテスト (RUN_TIMING_TESTS=1 で走る)")

SIZE = 64 * 1024
LIMIT_64K = 2.0          # 秒。最も短い hook の timeout
LIMIT_MAX = 8.0          # 秒。shellread が読む最大の長さ (MAX_LENGTH) での上限
# 同じ要素を繰り返して 64KB にする。先読み・入れ子・閉じない形・多数の小さなコマンドを含む
UNITS = [
    "(", "$(", "${x:-", '"', "'", "`", "<<E ", "a <<E\n", "{", "{ ", "[", "$[", "$((", "((", "\\", "#",
    "a;", "a ", "a\n", "a |", "a &&", "a>f ", "a <<<", "x=1 ", "x=(", "a=( ", "{a,", "a{b,c}", "a[b]",
    "time ", "! ", "if ", "if a; then ", "for x in ", "case x in ", "[[ ", "f() ", "function f ",
    "$'", '"$(', "a$(b)", "a`b`", "\"$(a '", "$(a \"", "`a '", "a ${x:-{", "<(", ">(", "=(",
    "a <<E\nb\nE\n", "$(a <<E\nb\nE\n)", "}", ")", ";", "&", "|", "$x", "a #c\n", "a\\\n", "{fd}>f ", "a=~ ",
    "X[", "X[a]=1 ", "X[a b]=1 ", "X['", "X[a]", "\\\n", "a \\\n", "$\\\n", "[a'", "[a\\", "[a]", "a[\"",
    "${x:1:'", "${x['", "$x[", "$x['", "x[a]=1 ", "\"${x[a}\" ", "${x['a']} ", "\"${x[1]:-'a'}\" ", "${x[", "a >&-", "{fd} >", "2&>f ", "a >>&", "\"${X[", "${X[", "\"${X[1", "a <<E\n${X[", "\"${X[a]:-'", "| time ", "[[ <(a) ]];", "\"${x:-'", "<<E\n\\\n", "a <<E\nb\\\n", "a\\\n b\n", "$=x ", ";\\\n",
]
# 線形かどうかを比で確かめる形 (小さなコマンドや置換が多い、時間のかかる形)
SCALING = ["a\n", "a;", "a`b`", "a$(b)", "a <<E\nb\nE\n", "{", "x=1 a>f 'b' \"c\" $d\n"]


def fill(unit: str, size: int) -> str:
    return (unit * (size // len(unit) + 1))[:size]


def best(cmd: str, dialect: str, tries: int = 2) -> float:
    out = float("inf")
    for _ in range(tries):
        t0 = time.perf_counter()
        sr.read(cmd, dialect)
        out = min(out, time.perf_counter() - t0)
    return out


def under(limit: float, call, tries: int = 3) -> float:
    """call() の時間。limit 以上なら測り直し、最小を返す (隣の負荷や GC で 1 回だけ跳ねた計測で落とさない)。"""
    out = float("inf")
    for _ in range(tries):
        t0 = time.perf_counter()
        call()
        out = min(out, time.perf_counter() - t0)
        if out < limit:
            break
    return out


@timing_test
class ReadingTime(unittest.TestCase):
    def test_adversarial_64k_inputs_fit_the_shortest_hook_timeout(self):
        slow = []
        for unit in UNITS:
            cmd = fill(unit, SIZE)
            for d in sr.DIALECTS:
                dt = under(LIMIT_64K, lambda: sr.read(cmd, d))
                if dt >= LIMIT_64K:
                    slow.append((round(dt, 2), d, unit))
        self.assertEqual(slow, [])

    def test_both_dialects_together_fit_the_shortest_hook_timeout(self):
        # read_all は 2 つの方言を読んで木を比べる。hook が両方の読みを使っても、最短の timeout に収まる
        slow = []
        for unit in SCALING + ["a |", "a &&", "X[a b]=1 c\n", "a \\\n b\n"]:
            cmd = fill(unit, SIZE)
            dt = under(LIMIT_64K, lambda: sr.read_all(cmd))
            if dt >= LIMIT_64K:
                slow.append((round(dt, 2), unit))
        self.assertEqual(slow, [])

    def test_nested_subscripts_fit_the_shortest_hook_timeout(self):
        # 開きを並べてから閉じを並べる形 (同じ単位の繰り返しでは作れない)。添字の範囲の検査が、開きごとに
        # 範囲の全体をなめても、入れ子の深さの上限で止まる
        slow = []
        for unit in ("$x[a", "$x[()", "$x[{}", "\"${x[a}\" ", "${x[a]#", "$[1+"):
            k = SIZE // (len(unit) + 1)
            cmd = "a " + unit * k + "]" * k
            for d in sr.DIALECTS:
                dt = under(LIMIT_64K, lambda: sr.read(cmd, d))
                if dt >= LIMIT_64K:
                    slow.append((round(dt, 2), d, unit))
        self.assertEqual(slow, [])

    def test_time_grows_about_linearly(self):
        bad = []
        for unit in SCALING:
            for d in sr.DIALECTS:
                small = best(fill(unit, SIZE // 8), d)
                large = best(fill(unit, SIZE), d)
                # 長さ 8 倍で時間が 24 倍を超えたら、線形でないとみなす (二乗なら 64 倍。測定の揺れを 3 倍まで見込む)
                if large > 24 * small and large > 0.05:
                    bad.append((unit, d, round(small, 4), round(large, 4)))
        self.assertEqual(bad, [])

    def test_longest_accepted_input(self):
        for unit in ("a\n", "a$(b)", "a <<E\nb\nE\n"):
            cmd = fill(unit, sr.MAX_LENGTH)
            for d in sr.DIALECTS:
                t0 = time.perf_counter()
                r = sr.read(cmd, d)
                self.assertLess(time.perf_counter() - t0, LIMIT_MAX, (unit, d))
                self.assertFalse(r.marked(sr.TOO_LARGE))

    def test_over_the_length_limit_returns_at_once(self):
        cmd = fill("a$(b) ", sr.MAX_LENGTH + 1)
        t0 = time.perf_counter()
        r = sr.read(cmd)
        self.assertLess(time.perf_counter() - t0, 0.05)
        self.assertTrue(r.marked(sr.TOO_LARGE))


if __name__ == "__main__":
    unittest.main()
