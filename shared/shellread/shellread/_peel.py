"""wrapper (`sudo`・`env`・`watch` など) を、呼び側が渡した表に従って剥がす。

shellread は既定の表を持たない。どの wrapper をどう剥がすかは plugin ごとの知識で、文法ではない。
"""
from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass

from ._read import read
from ._types import BASH32, Reading, Simple, Span, Word

MAX_LAYERS = 16
_ENV_ASSIGN_RE = re.compile(r"([A-Za-z_][A-Za-z0-9_]*)=(.*)", re.S)


@dataclass(frozen=True)
class Wrapper:
    """wrapper 1 つの剥がし方。

    name: wrapper の語の並び (`("sudo",)`・`("pnpm", "exec")`)。先頭の語は basename でも照合する
    value_options: どの形でも値を取る option (`-u root`・`-uroot`・`--user root`・`--user=root`)
    flag_options: 値を取らない option。`unknown="stop"` のときに、読み飛ばしてよい option を並べる
    stop_options: 現れたら後ろを読まない option (`sudo -l` のように、コマンドを実行しない形)
    cwd_options: 値が作業ディレクトリになる option (value_options にも入れる)
    shell_string: 後ろをシェルの文字列として実行する形。"args" は option の後ろの引数を空白でつないだもの
                  (`eval`・`watch`)、option 名 (`"-c"`) はその option の値 (`sh -c '…'`)
    assignments: option の後ろの `NAME=値` を読み飛ばして層に記録する (`env`)
    unknown: 表に無い option の扱い。"flag" は値なしとして読み飛ばす。"stop" は剥がすのをやめる
    """
    name: tuple[str, ...]
    value_options: frozenset = frozenset()
    flag_options: frozenset = frozenset()
    stop_options: frozenset = frozenset()
    cwd_options: frozenset = frozenset()
    shell_string: str | None = None
    assignments: bool = False
    unknown: str = "flag"


@dataclass(frozen=True)
class Option:
    name: str
    value: str | None      # 値を取らない option と、値が静的に決まらない option は None
    dynamic: bool = False  # 値はあるが静的に決まらない


@dataclass(frozen=True)
class Layer:
    """剥がした wrapper 1 層。"""
    name: tuple[str, ...]
    options: tuple[Option, ...]
    assignments: tuple[tuple[str, str], ...]   # `env NAME=値` の組
    cwd: Option | None                         # 作業ディレクトリを変える option (最後のもの)


@dataclass(frozen=True)
class Peeled:
    """剥がした結果。

    inner: 内側の単純コマンド (元の行頭の代入とリダイレクトはそのまま持つ)。剥がせなければ元のまま
    layers: 剥がした層 (外側から)
    stopped: 剥がすのをやめた理由。None は「wrapper でない語に着いた」
             "dynamic" (語が静的に決まらない) / "stop-option" / "unknown-option" / "no-command"
             (wrapper の後ろにコマンドが無い) / "shell-string" (文字列として実行する形に着いた) / "limit" /
             "error" (表や引数の形が決まりと違って読めなかった)
    script: shell_string の形で、中身を読み直した木 (位置は中身の文字列の中の添字)。静的に決まらなければ None
    """
    inner: Simple
    layers: tuple[Layer, ...]
    stopped: str | None
    script: Reading | None = None


def peel(simple: Simple, table: Iterable[Wrapper], dialect: str = BASH32) -> Peeled:
    """先頭の語が表にある wrapper なら、option を読み飛ばして内側のコマンドを返す。剥がせなくなるまで繰り返す。

    例外を投げない。表や引数の形が決まりと違って読めなかったときは、何も剥がさず `stopped="error"` を返す。
    """
    try:
        return _peel(simple, table, dialect)
    except Exception:  # 例外を投げない契約の受け皿 (表の形の誤りか、shellread の誤り)
        return Peeled(simple, (), "error")


def _peel(simple: Simple, table: Iterable[Wrapper], dialect: str) -> Peeled:
    by_first: dict[str, list[Wrapper]] = {}
    for w in table:
        if w.name:
            by_first.setdefault(w.name[0], []).append(w)
    for group in by_first.values():
        group.sort(key=lambda w: -len(w.name))
    words = list(simple.words)
    layers: list[Layer] = []
    stopped: str | None = "limit"
    script: Reading | None = None
    for _ in range(MAX_LAYERS):
        if not words:
            stopped = "no-command"
            break
        head = words[0].value
        if head is None:
            stopped = "dynamic"
            break
        wrapper = _match(by_first, head, words)
        if wrapper is None:
            stopped = None
            break
        got = _options(wrapper, words)
        if isinstance(got, str):
            stopped = got
            break
        layer, rest = got
        if wrapper.shell_string is not None:
            text = _script_text(wrapper, layer, rest)
            if text is False:
                # 文字列として実行する option が無い (`sh script.sh`): wrapper として剥がさない
                stopped = None
                break
            layers.append(layer)
            words = rest
            stopped = "shell-string"
            if isinstance(text, str):
                script = read(text, dialect)
            break
        if not rest:
            stopped = "no-command"
            break
        layers.append(layer)
        words = rest
    span = simple.span if not layers or not words else Span(words[0].span.start, simple.span.end)
    inner = simple if not layers else Simple(simple.assignments, tuple(words), simple.redirects, span)
    return Peeled(inner, tuple(layers), stopped, script)


def _match(by_first: dict[str, list[Wrapper]], head: str, words: list[Word]) -> Wrapper | None:
    for key in (head, head.rsplit("/", 1)[-1]):
        for w in by_first.get(key, ()):
            k = len(w.name)
            if k <= len(words) and all(words[j].value == w.name[j] for j in range(1, k)):
                return w
    return None


def _options(wrapper: Wrapper, words: list[Word]) -> tuple[Layer, list[Word]] | str:
    """option と `NAME=値` を読み飛ばし、(層, 残りの語) を返す。読めなければ、やめた理由の文字列を返す。"""
    opts: list[Option] = []
    assigns: list[tuple[str, str]] = []
    i = len(wrapper.name)
    n = len(words)
    while i < n:
        v = words[i].value
        if v is None:
            # option かコマンド語か決められない語。option をまだ読んでいる位置なら、剥がすのをやめる
            if _looks_like_option(words[i]):
                return "dynamic"
            break
        if v == "--":
            i += 1
            break
        if len(v) > 1 and v[0] == "-":
            if v.startswith("--"):
                name, eq, val = v.partition("=")
                if name in wrapper.stop_options:
                    return "stop-option"
                if name in wrapper.value_options:
                    if eq:
                        opts.append(Option(name, val))
                        i += 1
                    elif i + 1 < n:
                        nv = words[i + 1].value
                        opts.append(Option(name, nv, nv is None))
                        i += 2
                    else:
                        return "no-command"
                elif name in wrapper.flag_options or wrapper.unknown == "flag":
                    opts.append(Option(name, val if eq else None))
                    i += 1
                else:
                    return "unknown-option"
                continue
            j = 1
            used = 1
            while j < len(v):
                name = "-" + v[j]
                if name in wrapper.stop_options:
                    return "stop-option"
                if name in wrapper.value_options:
                    if j + 1 < len(v):
                        opts.append(Option(name, v[j + 1:]))
                    elif i + 1 < n:
                        nv = words[i + 1].value
                        opts.append(Option(name, nv, nv is None))
                        used = 2
                    else:
                        return "no-command"
                    break
                if name in wrapper.flag_options or wrapper.unknown == "flag":
                    opts.append(Option(name, None))
                    j += 1
                else:
                    return "unknown-option"
            i += used
            continue
        if wrapper.assignments:
            m = _ENV_ASSIGN_RE.fullmatch(v)
            if m:
                assigns.append((m.group(1), m.group(2)))
                i += 1
                continue
        break
    cwd = None
    for o in opts:
        if o.name in wrapper.cwd_options:
            cwd = o
    return Layer(wrapper.name, tuple(opts), tuple(assigns), cwd), words[i:]


def _looks_like_option(w: Word) -> bool:
    p = w.parts[0] if w.parts else None
    return p is not None and p.text is not None and p.text.startswith("-")


def _script_text(wrapper: Wrapper, layer: Layer, rest: list[Word]) -> str | None | bool:
    """文字列として実行される中身。静的に決まらなければ None、その形でなければ False。"""
    if wrapper.shell_string == "args":
        if not rest:
            return False
        values = [w.value for w in rest]
        if any(v is None for v in values):
            return None
        return " ".join(values)
    for o in layer.options:
        if o.name == wrapper.shell_string:
            return None if o.dynamic or o.value is None else o.value
    return False
