#!/usr/bin/env python3
"""テスト精査 (test audit) の入力を作る棚卸しツール。標準ライブラリのみ。

    timing PKG_ROOT [--top N] [--tsv OUT]
        PKG_ROOT で `python -m unittest discover tests` と同じ探索をし、テストごとの
        実時間を測る。遅いテスト (subprocess 起動・sleep・timeout 待ち) を特定する。
        setUpClass / setUpModule の時間はテストに載らないので「fixture 等」として別に出す
    families TESTS_DIR [--min N] [--top N] [--json OUT]
        テストメソッドを AST で正規化し、(a) 本体が完全一致する重複
        (b) リテラルだけが違う族 (表駆動 + subTest に統合できる候補) を列挙する

どちらも「候補」を出すだけで、消してよいかは判定しない。判定は test-audit.md の
必要性基準と削除ゲート (mutation で残りのテストが同じ変異を殺すこと) で行う。

scratch コピーで回す (shared checkout では回さない。手元専用ファイルの影響で
落ちる suite がある):

    git -C <repo> archive origin/main plugins/<p> | tar -x -C <scratch>/audit-src
"""
from __future__ import annotations

import argparse
import ast
import copy
import io
import json
import os
import statistics
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path


# ---------------------------------------------------------------- timing

class _TimingResult(unittest.TextTestResult):
    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.records: list[list] = []
        self._t0 = 0.0
        self._oc = "ok"
        self._in_test = False

    def startTest(self, test):
        self._t0 = time.perf_counter()
        self._oc = "ok"
        self._in_test = True
        super().startTest(test)

    def addFailure(self, test, err):
        self._oc = "fail"
        super().addFailure(test, err)

    def addError(self, test, err):
        if not self._in_test:  # setUpClass / setUpModule の失敗 (_ErrorHolder)
            self.records.append([str(test), 0.0, "fixture-error"])
        self._oc = "error"
        super().addError(test, err)

    def addSkip(self, test, reason):
        self._oc = "skip"
        super().addSkip(test, reason)

    def addSubTest(self, test, subtest, err):
        if err is not None:
            self._oc = "fail"
        super().addSubTest(test, subtest, err)

    def stopTest(self, test):
        self.records.append([test.id(), round(time.perf_counter() - self._t0, 4), self._oc])
        self._in_test = False
        super().stopTest(test)


def _timing_child(out: str) -> None:
    sys.path[0] = os.getcwd()  # python -m unittest と同じく、スクリプトの dir ではなく cwd から import する
    runner = unittest.TextTestRunner(stream=io.StringIO(), verbosity=0, resultclass=_TimingResult)
    t0 = time.perf_counter()
    prog = unittest.main(module=None, argv=["python -m unittest", "discover", "tests"],
                         testRunner=runner, exit=False)
    wall = time.perf_counter() - t0
    Path(out).write_text(json.dumps({"wall": wall, "records": prog.result.records}), encoding="utf-8")


def cmd_timing(a: argparse.Namespace) -> None:
    root = Path(a.pkg_root).resolve()
    if not (root / "tests").is_dir():
        sys.exit(f"tests/ が無い: {root}")
    out = Path(a.tsv or "/dev/null")
    # 結果の受け渡しは対象の repo の外に置く (前回の残りを今回の結果として読まないため)
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td) / "timing.json"
        p = subprocess.run([sys.executable, str(Path(__file__).resolve()), "_timing_child", str(tmp)],
                           cwd=str(root), env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"},
                           capture_output=True, text=True)
        if not tmp.exists():
            sys.exit(f"計測に失敗 (exit {p.returncode})\n{p.stderr[-2000:]}")
        data = json.loads(tmp.read_text(encoding="utf-8"))
    recs = sorted(data["records"], key=lambda r: -r[1])
    total = sum(r[1] for r in recs)
    n = len(recs)
    if a.tsv:
        with out.open("w", encoding="utf-8") as f:
            f.write("test_id\tseconds\toutcome\n")
            for r in recs:
                f.write(f"{r[0]}\t{r[1]}\t{r[2]}\n")
    bad = [r for r in recs if r[2] in ("fail", "error", "fixture-error")]
    print(f"suite: {root}")
    print(f"tests {n} / テスト合計 {total:.1f}s / 実時間 {data['wall']:.1f}s "
          f"(fixture 等 {max(data['wall'] - total, 0):.1f}s)")
    if n:
        top10 = recs[: max(1, n // 10)]
        print(f"上位 10% ({len(top10)} 件) が合計の {sum(r[1] for r in top10) / (total or 1):.0%} / "
              f"中央値 {statistics.median(r[1] for r in recs) * 1000:.1f}ms")
    if bad:
        print(f"失敗・エラー {len(bad)} 件: " + ", ".join(r[0] for r in bad[:5]))
    print(f"遅い順 上位 {a.top}:")
    for r in recs[: a.top]:
        print(f"  {r[1]:>7.2f}s  {r[0]}")


# ---------------------------------------------------------------- families

class _Blank(ast.NodeTransformer):
    def visit_Constant(self, node: ast.Constant) -> ast.AST:
        return ast.copy_location(ast.Constant(value="?"), node)


def _body_key(fn: ast.FunctionDef, blank: bool) -> str:
    body = fn.body
    if body and isinstance(body[0], ast.Expr) and isinstance(getattr(body[0], "value", None), ast.Constant) \
            and isinstance(body[0].value.value, str):
        body = body[1:]  # docstring は比較しない
    mod = ast.Module(body=copy.deepcopy(body) or [ast.Pass()], type_ignores=[])
    if blank:
        mod = _Blank().visit(mod)
    return ast.dump(mod, annotate_fields=False, include_attributes=False)


def cmd_families(a: argparse.Namespace) -> None:
    tdir = Path(a.tests_dir).resolve()
    methods = []
    for f in sorted(tdir.rglob("test_*.py")):
        try:
            tree = ast.parse(f.read_bytes(), str(f))  # bytes を渡すと coding 宣言に従って読む
        except (SyntaxError, ValueError, UnicodeDecodeError) as e:
            print(f"WARN: parse 失敗 {f}: {e}", file=sys.stderr)
            continue
        for cls in [n for n in ast.walk(tree) if isinstance(n, ast.ClassDef)]:
            tests = [fn for fn in cls.body if isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef))
                     and fn.name.startswith("test")]
            # 同じ本体でもクラス属性・setUp・基底クラスが違えば別のデータを検査している
            # (例: for case in self.CASES)。文脈ごと一致したものだけを重複・族とみなす
            ctx = ast.dump(ast.Module(body=[n for n in cls.body if n not in tests] + [
                ast.Expr(value=b) for b in cls.bases], type_ignores=[]),
                annotate_fields=False, include_attributes=False)
            for fn in tests:
                loc = (fn.end_lineno or fn.lineno) - fn.lineno + 1
                methods.append({
                    "id": f"{f.relative_to(tdir)}:{fn.lineno}:{cls.name}.{fn.name}",
                    "loc": loc,
                    "exact": ctx + _body_key(fn, blank=False),
                    "shape": ctx + _body_key(fn, blank=True),
                })
    exact: dict[str, list[dict]] = {}
    shape: dict[str, list[dict]] = {}
    for m in methods:
        exact.setdefault(m["exact"], []).append(m)
        shape.setdefault(m["shape"], []).append(m)
    dups = sorted([g for g in exact.values() if len(g) >= 2], key=lambda g: -len(g))
    fams = sorted([g for g in shape.values() if len(g) >= a.min],
                  key=lambda g: -(len(g) - 1) * statistics.mean(m["loc"] for m in g))
    total_loc = sum(m["loc"] for m in methods)
    dup_n = sum(len(g) - 1 for g in dups)
    fam_n = sum(len(g) for g in fams)
    # 表駆動にすると 1 件 1 行の表が残るので、その分を差し引いた粗い見込み
    fam_save = sum(max(int((len(g) - 1) * statistics.mean(m["loc"] for m in g)) - len(g), 0)
                   for g in fams)
    print(f"tests_dir: {tdir}")
    print(f"テストメソッド {len(methods)} 件 / 本体 {total_loc} 行")
    print(f"(a) 本体が完全一致する重複: {len(dups)} 組 / 余剰 {dup_n} 件")
    print(f"(b) リテラル違いの族 (>= {a.min}): {len(fams)} 族 / {fam_n} 件 "
          f"/ 表駆動にしたときの削減見込み ~{fam_save} 行")
    for g in dups[: a.top]:
        print(f"  dup x{len(g)}: " + " | ".join(m["id"] for m in g[:4]))
    for g in fams[: a.top]:
        print(f"  fam x{len(g)} (~{int(statistics.mean(m['loc'] for m in g))} 行/件): "
              + " | ".join(m["id"] for m in g[:3]) + (" …" if len(g) > 3 else ""))
    if a.json:
        Path(a.json).write_text(json.dumps({
            "methods": len(methods), "loc": total_loc,
            "duplicates": [[m["id"] for m in g] for g in dups],
            "families": [[m["id"] for m in g] for g in fams],
        }, ensure_ascii=False, indent=1), encoding="utf-8")


def main() -> None:
    if len(sys.argv) >= 3 and sys.argv[1] == "_timing_child":
        _timing_child(sys.argv[2])
        return
    ap = argparse.ArgumentParser(prog="test_inventory.py")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("timing")
    s.add_argument("pkg_root")
    s.add_argument("--top", type=int, default=15)
    s.add_argument("--tsv")
    s.set_defaults(fn=cmd_timing)
    s = sub.add_parser("families")
    s.add_argument("tests_dir")
    s.add_argument("--min", type=int, default=3)
    s.add_argument("--top", type=int, default=10)
    s.add_argument("--json")
    s.set_defaults(fn=cmd_families)
    a = ap.parse_args()
    a.fn(a)


if __name__ == "__main__":
    main()
