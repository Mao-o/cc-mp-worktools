"""入口: read / read_all。"""
from __future__ import annotations

import gc
from dataclasses import replace

from ._parse import Parser
from ._types import BASH32, DIALECT_SPLIT, DIALECTS, TOO_DEEP, UNPARSED, ZSH, List, Mark, Reading, Span


def _parse(command: str, dialect: str) -> Reading:
    """read の本体。内部の誤りは例外のまま出す (テストがここを呼んで、受け皿に隠れた誤りを見つける)。"""
    p = Parser(command, dialect)
    tree = p.run()
    marks = tuple(sorted(set(p.marks), key=lambda m: (m.span.start, m.span.end, m.reason)))
    comments = tuple(sorted(set(p.comments), key=lambda c: (c.start, c.end)))
    return Reading(dialect, (dialect,), tree, marks, comments, command)


def read(command: str, dialect: str = BASH32) -> Reading:
    """1 つの方言での読み。どんな入力でも Reading を返す。

    dialect は "bash32" か "zsh"。それ以外の値は "bash32" として読む。
    """
    if not isinstance(command, str):
        command = ""
    if dialect not in DIALECTS:
        dialect = BASH32
    # 木は小さな値を大量に作る。読みの間に循環参照の回収が何度も走ると、長い入力で時間が 2〜3 倍になる
    # (木に循環は無いので、回収するものも無い)。読みの間だけ止め、止める前の状態に戻す
    collecting = gc.isenabled()
    gc.disable()
    try:
        return _parse(command, dialect)
    except RecursionError:
        reason = TOO_DEEP
    except Exception:  # 例外を投げない契約の受け皿。ここに来るのは shellread の誤り
        reason = UNPARSED
    finally:
        if collecting:
            gc.enable()
    return Reading(dialect, (dialect,), List(()), (Mark(reason, Span(0, len(command))),), (), command)


def read_all(command: str) -> tuple[Reading, ...]:
    """bash 3.2 と zsh の読み。木も印も同じなら 1 つにまとめて返す。

    違うときは 2 つを返し、両方に `dialect-split` の印 (最初に違う最上位のコマンドから末尾まで) を付ける。
    和を取るか片方を使うかは呼び側が決める。
    """
    collecting = gc.isenabled()
    gc.disable()   # 2 つ目の読みと木の比較の間も止めておく (read と同じ理由)
    try:
        a = read(command, BASH32)
        b = read(command, ZSH)
        same = a.tree == b.tree and a.marks == b.marks
    finally:
        if collecting:
            gc.enable()
    if same:
        return (replace(a, dialects=DIALECTS),)
    start = len(command)
    ia, ib = a.tree.items, b.tree.items
    for k in range(max(len(ia), len(ib))):
        if k >= len(ia) or k >= len(ib) or ia[k] != ib[k]:
            start = min(x[k].span.start for x in (ia, ib) if k < len(x))
            break
    else:
        # 木は同じで印だけが違う: 違う印のうち最も手前から
        diff = set(a.marks) ^ set(b.marks)
        start = min((m.span.start for m in diff), default=0)
    split = Mark(DIALECT_SPLIT, Span(start, len(command)))
    return tuple(
        replace(r, marks=tuple(sorted(r.marks + (split,), key=lambda m: (m.span.start, m.span.end, m.reason))))
        for r in (a, b)
    )
