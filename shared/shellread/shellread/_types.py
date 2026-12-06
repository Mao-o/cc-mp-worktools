"""shellread が返す木の型。どれも変更しない値 (frozen)。位置は元のコマンド文字列の添字で持つ。"""
from __future__ import annotations

from dataclasses import dataclass

BASH32 = "bash32"
ZSH = "zsh"
DIALECTS = (BASH32, ZSH)

# 「決められない」の理由 (閉じた集合)。意味は README の表にある
UNCLOSED_QUOTE = "unclosed-quote"
UNCLOSED_HEREDOC = "unclosed-heredoc"
UNCLOSED_CONSTRUCT = "unclosed-construct"
DYNAMIC_WORD = "dynamic-word"
DYNAMIC_COMMAND = "dynamic-command"
UNREAD_BODY = "unread-body"
UNPARSED = "unparsed"
DIALECT_SPLIT = "dialect-split"
ALIAS_OR_FUNCTION = "alias-or-function"
TOO_LARGE = "too-large"
TOO_DEEP = "too-deep"
REASONS = (UNCLOSED_QUOTE, UNCLOSED_HEREDOC, UNCLOSED_CONSTRUCT, DYNAMIC_WORD, DYNAMIC_COMMAND, UNREAD_BODY,
           UNPARSED, DIALECT_SPLIT, ALIAS_OR_FUNCTION, TOO_LARGE, TOO_DEEP)
# その範囲の文字列を木が表していない (読んでいない・読めたとは言えない) 理由
UNREAD_REASONS = frozenset({UNCLOSED_QUOTE, UNCLOSED_HEREDOC, UNCLOSED_CONSTRUCT, UNREAD_BODY, UNPARSED,
                            DIALECT_SPLIT, TOO_LARGE, TOO_DEEP})

# 値が静的に決まる部品の種類
STATIC_KINDS = frozenset({"literal", "squote", "dquote", "ansi_c"})


@dataclass(frozen=True)
class Span:
    """元のコマンド文字列の中の範囲 [start, end)。"""
    start: int
    end: int


@dataclass(frozen=True)
class Part:
    """語を作る部品。

    kind: literal / squote / dquote / ansi_c (値が決まりうる) /
          param / cmdsub / backtick / arith / procsub / glob / tilde / brace / array (値は決まらない)
    text: 静的に決まる値 (引用符とバックスラッシュを外した後)。決まらなければ None
    quoted: 二重引用符の中にある
    body: cmdsub・backtick・procsub の中身を読めたときの木
    parts: param・arith・brace・array の中に現れた部品 (中の置換を辿るため)
    """
    kind: str
    span: Span
    text: str | None = None
    quoted: bool = False
    body: List | None = None
    parts: tuple[Part, ...] = ()


@dataclass(frozen=True)
class Word:
    span: Span
    parts: tuple[Part, ...]

    @property
    def value(self) -> str | None:
        """全部の部品が静的なら連結した値。1 つでも決まらなければ None。"""
        out = []
        for p in self.parts:
            if p.text is None:
                return None
            out.append(p.text)
        return "".join(out)

    @property
    def bare(self) -> str | None:
        """引用符もバックスラッシュも無い literal だけの語なら、その文字列 (予約語の判定に使う)。"""
        if len(self.parts) == 1 and self.parts[0].kind == "literal":
            p = self.parts[0]
            if p.text is not None and len(p.text) == p.span.end - p.span.start:
                return p.text
        return None


@dataclass(frozen=True)
class Assignment:
    """NAME=値 / NAME+=値 / NAME[添字]=値 / NAME=(…)。"""
    name: str
    op: str                      # "=" / "+="
    indexed: bool                # NAME[添字] の形
    value: Word | None           # 配列の代入は None (elements に要素の語が入る)
    elements: tuple[Word, ...]
    span: Span


@dataclass(frozen=True)
class Heredoc:
    delimiter: str               # 引用符を外した区切り語
    quoted: bool                 # 区切り語に引用がある (本文は展開されない)
    strip_tabs: bool             # `<<-`
    body: Span                   # 本文の範囲 (終端の行は含まない)
    closed: bool                 # 終端の行が見つかった
    parts: tuple[Part, ...]      # 引用の無い heredoc の本文に現れた置換


@dataclass(frozen=True)
class Redirect:
    fd: str | None               # 前に付いた fd (`2`)。zsh の `{name}` はその綴りのまま
    op: str                      # > >> >| < <> >& <& &> &>> << <<- <<< と zsh の `!` `|` 付きの形
    target: Word | None          # heredoc では区切り語の語
    heredoc: Heredoc | None
    span: Span


@dataclass(frozen=True)
class Simple:
    """単純コマンド。"""
    assignments: tuple[Assignment, ...]
    words: tuple[Word, ...]      # 先頭がコマンド語。代入やリダイレクトだけなら空
    redirects: tuple[Redirect, ...]
    span: Span


@dataclass(frozen=True)
class Compound:
    """サブシェル・グループ・制御構文・関数定義。

    kind: subshell / group / if / for / while / until / case / select / function / cond (`[[ ]]`) / arith (`(( ))`)
    body: 読めた本体 (if は条件と節の順、case は節の順)
    words: 本体の外にある語 (for の並び・case の対象と pattern・`[[ ]]` の中の語・算術式)
    name: 関数名、または for / select の変数名
    """
    kind: str
    body: tuple[List, ...]
    words: tuple[Word, ...]
    redirects: tuple[Redirect, ...]
    span: Span
    name: str | None = None


@dataclass(frozen=True)
class Pipeline:
    commands: tuple[Simple | Compound, ...]
    negated: bool
    timed: bool
    span: Span


@dataclass(frozen=True)
class AndOr:
    first: Pipeline
    rest: tuple[tuple[str, Pipeline], ...]   # ("&&" | "||", pipeline)
    terminator: str                          # ";" / "&" / "\n" / ""
    span: Span


@dataclass(frozen=True)
class List:
    items: tuple[AndOr, ...]


@dataclass(frozen=True)
class Mark:
    """決められない・読んでいない範囲。"""
    reason: str
    span: Span


@dataclass(frozen=True)
class Reading:
    dialect: str                 # この読みを作った方言
    dialects: tuple[str, ...]    # この読みが当てはまる方言 (read_all がまとめたときは 2 つ)
    tree: List
    marks: tuple[Mark, ...]
    comments: tuple[Span, ...]
    source: str

    def marked(self, *reasons: str) -> bool:
        return any(m.reason in reasons for m in self.marks)

    @property
    def unread(self) -> tuple[Mark, ...]:
        """木が表していない範囲の印。"""
        return tuple(m for m in self.marks if m.reason in UNREAD_REASONS)
