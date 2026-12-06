"""shellread: シェルのコマンド文字列を、bash 3.2 と zsh の文法として読んで木で返す。

標準ライブラリだけを使う。例外を投げない。読みは入力と方言だけで決まる。

    from shellread import read, read_all, walk, peel

    reading = read("cd sub && aws s3 ls", "bash32")
    for visit in walk(reading):
        visit.simple.words[0].value      # コマンド語 (静的に決まらなければ None)
    reading.marks                         # 決められない・読んでいない範囲

木の型・印の理由・契約は README.md にある。このパッケージは各 plugin にコピーして配るので、
パッケージの中の import は相対 import だけにする。
"""
from __future__ import annotations

from ._parse import MAX_DEPTH, MAX_LENGTH
from ._peel import Layer, Option, Peeled, Wrapper, peel
from ._read import read, read_all
from ._types import (
    ALIAS_OR_FUNCTION,
    BASH32,
    DIALECT_SPLIT,
    DIALECTS,
    DYNAMIC_COMMAND,
    DYNAMIC_WORD,
    REASONS,
    STATIC_KINDS,
    TOO_DEEP,
    TOO_LARGE,
    UNCLOSED_CONSTRUCT,
    UNCLOSED_HEREDOC,
    UNCLOSED_QUOTE,
    UNPARSED,
    UNREAD_BODY,
    UNREAD_REASONS,
    ZSH,
    AndOr,
    Assignment,
    Compound,
    Heredoc,
    List,
    Mark,
    Part,
    Pipeline,
    Reading,
    Redirect,
    Simple,
    Span,
    Word,
)
from ._walk import INTO_ALL, Visit, simples, walk

__version__ = "0.1.0"

__all__ = [
    "ALIAS_OR_FUNCTION", "BASH32", "DIALECTS", "DIALECT_SPLIT", "DYNAMIC_COMMAND", "DYNAMIC_WORD", "INTO_ALL",
    "MAX_DEPTH", "MAX_LENGTH", "REASONS", "STATIC_KINDS", "TOO_DEEP", "TOO_LARGE", "UNCLOSED_CONSTRUCT",
    "UNCLOSED_HEREDOC", "UNCLOSED_QUOTE", "UNPARSED", "UNREAD_BODY", "UNREAD_REASONS", "ZSH",
    "AndOr", "Assignment", "Compound", "Heredoc", "Layer", "List", "Mark", "Option", "Part", "Peeled",
    "Pipeline", "Reading", "Redirect", "Simple", "Span", "Visit", "Word", "Wrapper",
    "peel", "read", "read_all", "simples", "walk",
]
