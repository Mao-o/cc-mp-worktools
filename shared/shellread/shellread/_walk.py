"""木の中の単純コマンドを、実行される位置の情報を付けてたどる。"""
from __future__ import annotations

from dataclasses import dataclass

from ._types import Compound, List, Part, Pipeline, Reading, Redirect, Simple, Word

# 中に入れる入れ物の種類。walk の into に渡す
INTO_ALL = frozenset({
    "subshell", "group", "if", "for", "while", "until", "case", "select", "function",
    "cmdsub", "backtick", "procsub", "heredoc",
})


@dataclass(frozen=True)
class Visit:
    """単純コマンド 1 つと、それが置かれた位置。

    path: 外側から順の、入れ物と位置の印。入れ物は INTO_ALL の名前。位置の印は
          "&&" / "||" (その演算子の右側にある)、"|" (2 つ以上のコマンドのパイプラインの中)、
          "&" (背景で走るリストの中)、"!" (否定されたパイプラインの中)
    pipe_index / pipe_len: 自分のパイプラインの中の位置と長さ
    andor_op: 自分のパイプラインの直前の演算子 ("&&" / "||")。リストの先頭なら None
    background: 自分のリストが `&` で終わる
    negated: 自分のパイプラインが `!` で否定されている
    """
    simple: Simple
    path: tuple[str, ...]
    pipe_index: int
    pipe_len: int
    andor_op: str | None
    background: bool
    negated: bool


def walk(reading: Reading | List, into=INTO_ALL) -> list[Visit]:
    """単純コマンドを順に返す。置換の中身は、それを含むコマンドより先に返す (実行される順)。

    into に無い種類の入れ物には入らない (例: `into=INTO_ALL - {"function"}` で関数の本体を飛ばす)。
    """
    out: list[Visit] = []
    tree = reading.tree if isinstance(reading, Reading) else reading
    if not isinstance(tree, List):
        return out
    try:
        kinds = frozenset(into)
    except TypeError:
        kinds = INTO_ALL
    _list(tree, (), kinds, out)
    return out


def simples(reading: Reading | List, into=INTO_ALL) -> list[Simple]:
    return [v.simple for v in walk(reading, into)]


def _list(lst: List, path: tuple[str, ...], into: frozenset, out: list[Visit]) -> None:
    for item in lst.items:
        bg = item.terminator == "&"
        _pipeline(item.first, None, bg, path, into, out)
        for op, p in item.rest:
            _pipeline(p, op, bg, path, into, out)


def _pipeline(p: Pipeline, op: str | None, bg: bool, path: tuple[str, ...], into: frozenset,
              out: list[Visit]) -> None:
    n = len(p.commands)
    inner = path
    if op is not None:
        inner += (op,)
    if bg:
        inner += ("&",)
    if p.negated:
        inner += ("!",)
    if n > 1:
        inner += ("|",)
    for k, c in enumerate(p.commands):
        if isinstance(c, Simple):
            for a in c.assignments:
                if a.value is not None:
                    _word(a.value, inner, into, out)
                for w in a.elements:
                    _word(w, inner, into, out)
            for w in c.words:
                _word(w, inner, into, out)
            _redirects(c.redirects, inner, into, out)
            out.append(Visit(c, path, k, n, op, bg, p.negated))
        else:
            _compound(c, inner, into, out)


def _compound(c: Compound, path: tuple[str, ...], into: frozenset, out: list[Visit]) -> None:
    # 複合コマンドでは、リダイレクトの先の置換が最初に実行される (`for x in $(a); do b; done >$(c)` は c → a → b)
    _redirects(c.redirects, path, into, out)
    for w in c.words:
        _word(w, path, into, out)
    if c.kind in into:
        sub = path + (c.kind,)
        for body in c.body:
            _list(body, sub, into, out)


def _redirects(redirects: tuple[Redirect, ...], path: tuple[str, ...], into: frozenset,
               out: list[Visit]) -> None:
    for r in redirects:
        if r.heredoc is not None:
            if "heredoc" in into:
                for part in r.heredoc.parts:
                    _part(part, path + ("heredoc",), into, out)
        elif r.target is not None:
            _word(r.target, path, into, out)


def _word(w: Word, path: tuple[str, ...], into: frozenset, out: list[Visit]) -> None:
    for part in w.parts:
        if part.body is not None or part.parts:
            _part(part, path, into, out)


def _part(part: Part, path: tuple[str, ...], into: frozenset, out: list[Visit]) -> None:
    if part.body is not None and part.kind in into:
        _list(part.body, path + (part.kind,), into, out)
    for child in part.parts:
        if child.body is not None or child.parts:
            _part(child, path, into, out)
