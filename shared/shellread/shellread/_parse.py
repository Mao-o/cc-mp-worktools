"""字句と構文の読み (bash 3.2 と zsh の既定の挙動)。

1 つの文字列を、位置を進めながら 1 回だけ読む。読みは入力と方言だけで決まり、呼び側の関心では
変わらない。構文として読めなくなったら、そこで止まって印 (`unparsed` など) を残し、それまでに
読めた木を返す。印の範囲にある木は当てにしない (実シェルは別の読み方をするか、実行を拒む)。

速さの決まり: どの位置も定数回しか読まない。先読み (`{` の対応・`[` の対応・語の先読み) は
結果を覚えておき、同じ範囲を読み直さない。入れ子は MAX_DEPTH で止める。
"""
from __future__ import annotations

import re

from ._types import (
    ALIAS_OR_FUNCTION,
    DYNAMIC_COMMAND,
    DYNAMIC_WORD,
    STATIC_KINDS,
    TOO_DEEP,
    TOO_LARGE,
    UNCLOSED_CONSTRUCT,
    UNCLOSED_HEREDOC,
    UNCLOSED_QUOTE,
    UNPARSED,
    UNREAD_BODY,
    ZSH,
    AndOr,
    Assignment,
    Compound,
    Heredoc,
    List,
    Mark,
    Part,
    Pipeline,
    Redirect,
    Simple,
    Span,
    Word,
)

MAX_LENGTH = 262144   # これより長い入力は読まない (too-large)
MAX_DEPTH = 32        # 置換・サブシェル・制御構文・${…} の入れ子の上限 (too-deep)

_META = frozenset(" \t\n|&;()<>")
_META_RE = re.compile(r"[ \t\n|&;()<>]")
_LIT_RE = re.compile(r"[^ \t\n|&;()<>\\'\"$`*?\[{]+")
_DQ_LIT_RE = re.compile(r"[^\"\\$`]+")
_HD_LIT_RE = re.compile(r"[^\\$`]+")
_NAME_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
_ASSIGN_RE = re.compile(r"([A-Za-z_][A-Za-z0-9_]*)(\[[^\]\n$`'\"\\ \t()|&;<>]*\])?(\+?=)")
_ARG_TILDE_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*\+?=(?:[^'\"\\$`]*:)?~")
_FD_VAR_RE = re.compile(r"\{[A-Za-z_][A-Za-z0-9_]*\}(?=(?:[ \t]|\\\n)*[<>])")
# zsh の `$name[添字]` の添字に現れたら、添字の閉じを決めない文字 (語の区切り・引用符・エスケープ)
_SUB_STOP_RE = re.compile(r"[ \t\n;&|<>'\"\\]")
_SUB_NEST_RE = re.compile(r"[(){}`]")
_CHILD_RE = re.compile(r"[$`\\]")
_PARAM_RE = re.compile(r"[{}\\'\"$`]")
_PARAM_ZSH_RE = re.compile(r"[{}\\'\"$`\[\]]")
_BT_RE = re.compile(r"[`\\]")
_BRACKET_RE = re.compile(r"[\[\]]")
_BASH_DQ_RE = re.compile(r"[\"\\`$]")
_ANON_FN_RE = re.compile(r"\([ \t]*\)")
_CONT_RE = re.compile(r"(?:\\\n)+")
_SUBSCRIPT_RE = re.compile(r"[\[\]\\'\"$`]")
_NAME_LB_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*\[")
_RB_RE = re.compile(r"[\] \t\n|&;()<>\\'\"$`]")
_PARAM_HEAD_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*|[0-9]+|[?!$#@*-]")
_BLANK = frozenset(" \t\n")
# 行の継続 (バックスラッシュ + 改行) を、空白を挟まずに読み飛ばしてよい前後の文字
_CONT_PREV = frozenset(";|&(<>`")
_CONT_NEXT = frozenset("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_./-\"'$")
_SPECIAL_PARAMS = frozenset("?!$#@*-")
_ANSI_SIMPLE = {"n": "\n", "t": "\t", "r": "\r", "\\": "\\", "'": "'", '"': '"', "a": "\a", "b": "\b",
                "f": "\f", "v": "\v", "e": "\x1b"}

_BASH_REDIR = ("<<<", "<<-", "<<", "<>", "<&", "<", ">>", ">&", ">|", ">", "&>")
_ZSH_REDIR = ("<<<", "<<-", "<<", "<>", "<&", "<", ">>&|", ">>&!", ">>&", ">>|", ">>!", ">>", ">&|", ">&!", ">&", ">|", ">!", ">",
              "&>>|", "&>>!", "&>>", "&>|", "&>!", "&>")
_CASE_TERMS = frozenset({";;", ";&", ";;&", ";|"})
_CLOSERS = frozenset({"then", "elif", "else", "fi", "do", "done", "esac", "}"})
_ZSH_RESERVED = frozenset({"repeat", "foreach", "coproc", "end"})
_DECL = frozenset({"export", "declare", "typeset", "local", "readonly", "integer", "float"})
_COMPOUND = {"if": "_if", "while": "_while", "until": "_while", "for": "_for", "select": "_for",
             "case": "_case", "function": "_function_kw", "[[": "_cond"}

_NONE = frozenset()
_CLOSE_PAREN = frozenset({")"})
_CLOSE_BRACE = frozenset({"}"})
_STOP_THEN = frozenset({"then"})
_STOP_IF_BODY = frozenset({"elif", "else", "fi"})
_STOP_FI = frozenset({"fi"})
_STOP_DO = frozenset({"do"})
_STOP_DONE = frozenset({"done"})
_STOP_CASE = frozenset({";;", "esac"})


def _sub_balanced(s: str, a: int, b: int) -> bool:
    """添字の範囲 [a, b) で、丸括弧と波括弧が範囲の中で閉じ、バッククォートが対になっているか。"""
    paren = brace = ticks = 0
    for m in _SUB_NEST_RE.finditer(s, a, b):
        c = m.group()
        if c == "(":
            paren += 1
        elif c == ")":
            paren -= 1
            if paren < 0:
                return False
        elif c == "{":
            brace += 1
        elif c == "}":
            brace -= 1
            if brace < 0:
                return False
        else:
            ticks ^= 1
    return not (paren or brace or ticks)


class Parser:
    def __init__(self, source: str, dialect: str):
        self.s = source
        self.N = self.n = len(source)
        self.i = 0
        self.zsh = dialect == ZSH
        self.marks: list[Mark] = []
        self.comments: list[Span] = []
        self.depth = 0
        self.stopped = False
        self.heredocs: list[Heredoc] = []
        self.top_start = 0
        self.groups = 0
        self.redir_ops = _ZSH_REDIR if self.zsh else _BASH_REDIR
        self._peeked: dict[int, tuple[Word | None, int]] = {}
        self._fn_marked = False
        self._brace: dict[int, bool] = {}
        self._brace_until = 0
        self._next_rb = -1
        self._rb_until = 0
        self._rb_verdict = False
        self._brackets: dict[int, int] | None = None
        self._zsub = 0   # zsh: いま読んでいる ${…} を囲む添字の括弧 `[` の深さ (外側の ${…} の分も数える)
        self._scan_depth = 0

    # --- 印と停止 -------------------------------------------------------------------------

    def mark(self, reason: str, start: int, end: int | None = None) -> None:
        self.marks.append(Mark(reason, Span(start, self.N if end is None else end)))

    def stop(self, reason: str = UNPARSED) -> None:
        """ここから先は構文として読めない。いま読んでいる最上位のコマンドの先頭から末尾までを印にする。"""
        if not self.stopped:
            self.stopped = True
            self.mark(reason, self.top_start)
        self.i = self.n = self.N

    def _enter(self) -> bool:
        if self.depth >= MAX_DEPTH:
            self.stop(TOO_DEEP)
            return False
        self.depth += 1
        return True

    def run(self) -> List:
        if self.N > MAX_LENGTH:
            self.mark(TOO_LARGE, 0)
            return List(())
        tree = self._list(_NONE)
        self.n = self.N
        self.i = self.N
        self._close_scope()
        return tree

    # --- 空白・comment・改行・heredoc -----------------------------------------------------

    def _blanks(self) -> None:
        s = self.s
        while self.i < self.n:
            c = s[self.i]
            if c == " " or c == "\t":
                self.i += 1
            elif c == "\\" and self.i + 1 < self.n and s[self.i + 1] == "\n":
                if not self._continuation(False):
                    return
            elif c == "#":
                j = s.find("\n", self.i, self.n)
                if j < 0:
                    j = self.n
                self.comments.append(Span(self.i, j))
                self.i = j
            else:
                return

    def _continuation(self, in_word: bool) -> bool:
        """引用の外の行の継続 (バックスラッシュ + 改行の並び) を読み飛ばす。読み飛ばしたら True。

        シェルは字句に切る前にこれを取り除くので、前後の文字がつながって別の字句 (予約語・代入・`&&`・
        `2>`・`$(` など) になりうる。前か後ろが空白なら何もつながらないので、読み飛ばす (語の途中で
        後ろが空白なら、語をそこで終える)。空白を挟まない形は、区切りの記号の直後に語の文字が続くとき
        だけ読み飛ばし、それ以外 (語の途中・記号の途中) は読まずに止まる。
        """
        s = self.s
        i = self.i
        k = _CONT_RE.match(s, i, self.n).end()
        nxt = s[k] if k < self.n else " "
        if in_word:
            if nxt in _BLANK:
                return False          # 語はここで終わる。継続は、後ろの空白と一緒に _blanks が読み飛ばす
            self.stop()
            return False
        prev = s[i - 1] if i > 0 else " "
        if prev in _BLANK or nxt in _BLANK or (
                prev in _CONT_PREV and nxt in _CONT_NEXT and not (prev == "<" and nxt == "-")):   # `<<` + `-` は `<<-`
            self.i = k
            return True
        self.stop()
        return False

    def _blanks_nl(self) -> None:
        while True:
            self._blanks()
            if self.i < self.n and self.s[self.i] == "\n":
                self._newline()
            else:
                return

    def _newline(self) -> None:
        self.i += 1
        if self.heredocs:
            self._read_heredocs()

    def _read_heredocs(self) -> None:
        pending, self.heredocs = self.heredocs, []
        s = self.s
        for h in pending:
            start = self.i
            end = self.n
            closed = False
            limit = len(h.delimiter) + 1
            held: tuple[int, str] | None = None   # 行の継続でつながっている途中の行 (先頭の位置, ここまでの中身)
            while self.i < self.n:
                j = s.find("\n", self.i, self.n)
                line_end = self.n if j < 0 else j
                line_start = self.i
                line = s[line_start:line_end]
                self.i = line_end + 1 if j >= 0 else self.n
                if held is not None:
                    line_start, line = held[0], held[1] + line
                    held = None
                elif h.strip_tabs:
                    line = line.lstrip("\t")   # タブを落とすのは、つないだ行の先頭だけ
                if not h.quoted and j >= 0 and self._odd_backslashes(line_end):
                    # 引用の無い heredoc は、行の継続を取り除いてから終端と比べる
                    held = (line_start, line[:-1][:limit])
                    continue
                if line == h.delimiter:
                    end = line_start
                    closed = True
                    break
            self._fill_heredoc(h, start, end, closed)

    def _odd_backslashes(self, end: int) -> bool:
        """位置 end の直前に、バックスラッシュが奇数個並んでいるか。"""
        s = self.s
        k = end
        while k > 0 and s[k - 1] == "\\":
            k -= 1
        return (end - k) % 2 == 1

    def _fill_heredoc(self, h: Heredoc, start: int, end: int, closed: bool) -> None:
        parts: tuple[Part, ...] = ()
        if not h.quoted and end > start and not self.stopped:
            save_i, save_n = self.i, self.n
            self.i, self.n = start, end
            parts = tuple(p for p in self._dq_content(True) if p.kind not in STATIC_KINDS)
            if not self.stopped:
                self.i, self.n = save_i, save_n
        object.__setattr__(h, "body", Span(start, end))
        object.__setattr__(h, "closed", closed)
        object.__setattr__(h, "parts", parts)
        if not closed:
            self.mark(UNCLOSED_HEREDOC, start, end)

    def _close_scope(self) -> None:
        """置換や入力の終わりで、本文がまだ来ていない heredoc を空の本文で閉じる。"""
        pending, self.heredocs = self.heredocs, []
        at = min(self.i, self.N)
        for h in pending:
            self._fill_heredoc(h, at, at, False)

    # --- 語 -------------------------------------------------------------------------------

    def _peek_word(self) -> Word | None:
        at = self.i
        ent = self._peeked.get(at)
        if ent is None:
            w = self._word()
            ent = (w, self.i)
            self._peeked[at] = ent
            if not self.stopped:
                self.i = at
        return ent[0]

    def _take_word(self) -> Word | None:
        ent = self._peeked.pop(self.i, None)
        if ent is None:
            return self._word()
        if not self.stopped:
            self.i = ent[1]
        return ent[0]

    def _word(self, assign_value: bool = False) -> Word | None:
        s = self.s
        start = self.i
        parts: list[Part] = []
        buf: list[str] = []
        lit_start = start
        tilde_later = False

        def flush(end: int) -> None:
            if buf:
                parts.append(Part("literal", Span(lit_start, end), "".join(buf)))
                buf.clear()

        if self.i < self.n:
            c = s[self.i]
            if c == "~":
                parts.append(Part("tilde", Span(start, start + 1)))
                self.i += 1
            elif c == "=" and self.zsh and self.i + 1 < self.n:
                nxt = s[self.i + 1]
                if nxt == "(":
                    parts.append(self._subst("procsub", 2, False))
                elif nxt not in _META and nxt != "=":
                    parts.append(Part("glob", Span(start, start + 1)))
                    self.i += 1
        while self.i < self.n:
            c = s[self.i]
            if c in _META:
                if (c == "<" or c == ">") and self.i + 1 < self.n and s[self.i + 1] == "(":
                    flush(self.i)
                    parts.append(self._subst("procsub", 2, False))
                    continue
                break
            if c == "\\":
                if self.i + 1 >= self.n:
                    # 末尾のバックスラッシュ: bash は捨て、zsh は空の語を作る
                    flush(self.i)
                    self.i += 1
                    if self.zsh and not parts:
                        parts.append(Part("literal", Span(self.i - 1, self.i), ""))
                    break
                nxt = s[self.i + 1]
                if nxt == "\n":
                    if self.i == start and not parts:
                        # 語の先頭 (代入の値など): 後ろが語の文字なら読み飛ばして、そこから語を始める
                        k = _CONT_RE.match(s, self.i, self.n).end()
                        if k < self.n and s[k] in _CONT_NEXT:
                            self.i = start = lit_start = k
                            continue
                    self._continuation(True)
                    break
                if not buf:
                    lit_start = self.i
                buf.append(nxt)
                self.i += 2
            elif c == "'":
                flush(self.i)
                k = s.find("'", self.i + 1, self.n)
                if k < 0:
                    self.mark(UNCLOSED_QUOTE, self.i)
                    parts.append(Part("squote", Span(self.i, self.n), s[self.i + 1:self.n]))
                    self.i = self.n
                else:
                    parts.append(Part("squote", Span(self.i, k + 1), s[self.i + 1:k]))
                    self.i = k + 1
            elif c == '"':
                flush(self.i)
                parts.extend(self._dquote())
            elif c == "$":
                at = self.i
                got = self._dollar(False)
                if got is None:
                    if not buf:
                        lit_start = at
                    buf.append("$")
                else:
                    flush(at)
                    parts.extend(got)
            elif c == "`":
                flush(self.i)
                parts.append(self._backtick(False))
            elif c == "*" or c == "?":
                flush(self.i)
                parts.append(Part("glob", Span(self.i, self.i + 1)))
                self.i += 1
            elif c == "[":
                if self._bracket_ahead():
                    flush(self.i)
                    parts.append(Part("glob", Span(self.i, self.i + 1)))
                else:
                    if not buf:
                        lit_start = self.i
                    buf.append("[")
                self.i += 1
            elif c == "{":
                if self._brace_ahead():
                    flush(self.i)
                    parts.append(Part("brace", Span(self.i, self.i + 1)))
                else:
                    if not buf:
                        lit_start = self.i
                    buf.append("{")
                self.i += 1
            else:
                m = _LIT_RE.match(s, self.i, self.n)
                if not buf:
                    lit_start = self.i
                text = m.group()
                if assign_value and ":~" in text:
                    tilde_later = True
                buf.append(text)
                self.i = m.end()
        end = min(self.i, self.N)
        flush(end)
        if tilde_later:
            parts.append(Part("tilde", Span(end, end)))
        if not parts:
            return None
        return Word(Span(start, end), tuple(parts))

    def _bracket_ahead(self) -> bool:
        """`[` の後ろ、語が終わる前に `]` があるか (glob の括弧式になりうるか)。

        引用符や展開が先に現れたら対応は追わず、後ろのどこかに `]` があれば「なりうる」とする
        (`[a' 'b]` は 1 つの括弧式)。結果は、走査した範囲のあいだ覚えておく。
        """
        i = self.i
        if i < self._rb_until:
            return self._rb_verdict
        s = self.s
        n = self.n
        j = i + 1
        verdict = False
        while j < n:
            m = _RB_RE.search(s, j, n)
            if not m:
                j = n
                break
            j = m.start()
            c = s[j]
            if c == "]":
                verdict = True
                break
            if c == "\\":
                j += 2
                continue
            if c in "'\"$`":
                if self._next_rb < j:
                    k = s.find("]", j, n)
                    self._next_rb = n if k < 0 else k
                verdict = self._next_rb < n
            break
        self._rb_until = j
        self._rb_verdict = verdict
        return verdict

    def _brace_ahead(self) -> bool:
        """`{` がブレース展開になりうるか。語の終わりまでを 1 回だけ走査して、対応を覚えておく。"""
        i = self.i
        if i < self._brace_until:
            return self._brace.get(i, False)
        s = self.s
        stack: list[list] = []
        j = i
        verdict = False
        while j < self.n:
            c = s[j]
            if c in _META:
                break
            if c == "{":
                stack.append([j, False])
            elif c == "}":
                if stack:
                    pos, sep = stack.pop()
                    self._brace[pos] = sep
                    if not stack:
                        j += 1
                        break
            elif c == ",":
                if stack:
                    stack[-1][1] = True
            elif c == ".":
                if stack and s.startswith("..", j):
                    stack[-1][1] = True
            elif c in "'\"$`\\":
                verdict = True   # 引用や展開をまたぐ対応は追わず、展開になりうるとする
                break
            j += 1
        for pos, _sep in stack:
            self._brace[pos] = verdict
        self._brace_until = j
        return self._brace.get(i, False)

    def _dquote(self) -> list[Part]:
        start = self.i
        self.i += 1
        parts = self._dq_content(False)
        if self.i < self.n and self.s[self.i] == '"':
            self.i += 1
        elif not self.stopped:
            self.mark(UNCLOSED_QUOTE, start)
            self.i = self.n
        if not parts:
            parts.append(Part("dquote", Span(start, min(self.i, self.N)), "", True))
        return parts

    def _dq_content(self, heredoc: bool) -> list[Part]:
        """二重引用符の中身 (閉じの `"` の手前まで) か、引用の無い heredoc の本文を読む。"""
        s = self.s
        parts: list[Part] = []
        buf: list[str] = []
        lit_start = self.i
        lit_re = _HD_LIT_RE if heredoc else _DQ_LIT_RE

        def flush(end: int) -> None:
            if buf:
                parts.append(Part("dquote", Span(lit_start, end), "".join(buf), True))
                buf.clear()

        while self.i < self.n:
            c = s[self.i]
            if c == '"' and not heredoc:
                break
            if c == "\\":
                nxt = s[self.i + 1] if self.i + 1 < self.n else ""
                if nxt == "\n":
                    self.i += 2
                    continue
                if not buf:
                    lit_start = self.i
                if nxt and (nxt in "$`\\" or (nxt == '"' and not heredoc)):
                    buf.append(nxt)
                    self.i += 2
                else:
                    buf.append("\\")
                    self.i += 1
            elif c == "$":
                at = self.i
                if self.zsh and not heredoc and s.startswith("\\\n", at + 1) and at + 2 < self.n:
                    # zsh の二重引用符の中の `$` + 行の継続: 名前が続けば展開になり、`(` が続いても
                    # 置換にはならない。値を決めず、後ろは文字として読む
                    flush(at)
                    parts.append(Part("param", Span(at, at + 1), None, True))
                    self.i = at + 1
                    continue
                got = self._dollar(True)
                if got is None:
                    if not buf:
                        lit_start = at
                    buf.append("$")
                else:
                    flush(at)
                    parts.extend(got)
            elif c == "`":
                flush(self.i)
                parts.append(self._backtick(True))
            else:
                m = lit_re.match(s, self.i, self.n)
                if not buf:
                    lit_start = self.i
                buf.append(m.group())
                self.i = m.end()
        flush(min(self.i, self.N))
        return parts

    def _dollar(self, quoted: bool) -> list[Part] | None:
        """`$` で始まる展開を読む。展開でなければ 1 文字進めて None を返す (`$` は literal)。"""
        s = self.s
        i = self.i
        j = i + 1
        if s.startswith("\\\n", j) and j + 1 < self.n:
            # `$` の直後の行の継続は取り除かれ、後ろの文字とつながって展開になる
            j = _CONT_RE.match(s, j, self.n).end()
        c = s[j] if j < self.n else ""
        if c == "(":
            if j + 1 < self.n and s[j + 1] == "(":
                end = self._arith_end(j + 2)
                if end >= 0:
                    return [self._arith(i, j + 2, end, end + 2, quoted)]
            return [self._subst("cmdsub", j + 1 - i, quoted)]
        if c == "{":
            return [self._param(quoted, j + 1 - i)]
        if c == "[":
            end = self._bracket_end(j + 1)
            if end >= 0:
                return [self._arith(i, j + 1, end, end + 1, quoted)]
        elif c == "'" and not quoted:
            return [self._ansi_c(j + 1 - i)]
        elif c == '"' and not quoted and not self.zsh:
            # bash の `$"…"` は二重引用符と同じ値になる。zsh は `$` を literal にする
            self.i = j
            return self._dquote()
        m = _NAME_RE.match(s, j, self.n)
        if m:
            self.i = m.end()
            if self.zsh and self.i < self.n and s[self.i] == "[":
                # zsh の `$name[添字]`: 添字は算術として読まれ、中の置換は実行される。
                # 対応する `]` は括弧の数だけで探しているので、間に語の区切り・引用符・エスケープがあると、
                # zsh が読む添字の範囲と合わない (`cmd $x[1 | cmd2 ]`・`cmd $x['a]' | cmd2 '] x'` は cmd2 を
                # 起動する)。`]` が入れ子の `${…}`・`(…)`・バッククォートの中にある形も合わない
                # (`cmd ${z:-$x[${y:-]}] arg}`)。その形は読まない
                end = self._bracket_end(self.i + 1)
                if end >= 0 and (_SUB_STOP_RE.search(s, self.i + 1, end)
                                 or not _sub_balanced(s, self.i + 1, end)):
                    self.stop()
                    return [Part("param", Span(i, self.N), None, quoted)]
                if end >= 0:
                    parts = self._children(self.i + 1, end)
                    if not self.stopped:
                        self.i = end + 1
                    return [Part("param", Span(i, min(self.i, self.N)), None, quoted, None, parts)]
            return [Part("param", Span(i, self.i), None, quoted)]
        if c and ("0" <= c <= "9" or c in _SPECIAL_PARAMS or (self.zsh and c in "=~^+")):
            # zsh の `$=name`・`$~name`・`$^name`・`$+name` は、後ろの名前の展開の仕方を変える印
            self.i = j + 1
            return [Part("param", Span(i, self.i), None, quoted)]
        self.i = i + 1
        return None

    def _arith_end(self, j: int) -> int:
        """`((` の中身の先頭 j から、対応する `))` の位置を返す。算術として閉じなければ -1。"""
        s = self.s
        depth = 0
        while j < self.n:
            c = s[j]
            if c == "(":
                depth += 1
            elif c == ")":
                if depth == 0:
                    return j if j + 1 < self.n and s[j + 1] == ")" else -1
                depth -= 1
            elif c == "\\":
                j += 1
            elif c == "'" or c == '"':
                k = s.find(c, j + 1, self.n)
                if k < 0:
                    return -1
                j = k
            j += 1
        return -1

    def _bracket_end(self, j: int) -> int:
        """`$[` の `[` (位置 j - 1) に対応する `]` の位置。無ければ -1。対応は入力全体で 1 回だけ数える。"""
        if self._brackets is None:
            pairs: dict[int, int] = {}
            stack: list[int] = []
            for m in _BRACKET_RE.finditer(self.s):
                if m.group() == "[":
                    stack.append(m.start())
                elif stack:
                    pairs[stack.pop()] = m.start()
            self._brackets = pairs
        end = self._brackets.get(j - 1, -1)
        return end if end < self.n else -1

    def _arith(self, start: int, a: int, b: int, end: int, quoted: bool) -> Part:
        parts = self._children(a, b)
        if not self.stopped:
            self.i = end
        return Part("arith", Span(start, end), None, quoted, None, parts)

    def _children(self, a: int, b: int) -> tuple[Part, ...]:
        """範囲 [a, b) に現れる展開だけを拾う (算術式の中)。"""
        if not self._enter():
            return ()
        s = self.s
        save_i, save_n = self.i, self.n
        self.i, self.n = a, b
        out: list[Part] = []
        while self.i < self.n:
            m = _CHILD_RE.search(s, self.i, self.n)
            if not m:
                break
            self.i = m.start()
            c = s[self.i]
            if c == "\\":
                self.i += 2
            elif c == "$":
                got = self._dollar(True)
                if got:
                    out.extend(got)
            else:
                out.append(self._backtick(True))
        self.depth -= 1
        if not self.stopped:
            self.i, self.n = save_i, save_n
        return tuple(out)

    def _param(self, quoted: bool, open_len: int = 2) -> Part:
        start = self.i
        if not self._enter():
            return Part("param", Span(start, self.N), None, quoted)
        s = self.s
        self.i += open_len
        # ${…} の中の `'` は、「閉じの `}` を探すときに対にして数えるか」と「対の中が静的か」が別に決まる。
        #
        # - zsh の二重引用符の中 (と heredoc の本文): 対にしない。`'` はただの文字で、後ろの置換は実行される
        # - bash 3.2 の二重引用符の中: 対にして数える。対の中が静的なのは、前後を削る演算子 (`#`・`%`) の
        #   pattern の中だけ。ほかの演算子 (`:-`・`/` など) は対の中の置換も実行する
        #   (`"${x:-'$(cmd)'}"`・`"${x/a/'$(cmd)'}"`・`"${x:-'}"'$(cmd)'"'}"` は cmd を実行する)
        # - 引用の外: 対にして数える。対の中は静的。ただし算術として読まれる場所は置換が実行される:
        #   部分文字列の offset と length (`${x:1:'$(cmd)'}`)、zsh の添字と param flag (`${x['$(cmd)']}`)
        # - zsh の添字の括弧の中 (`${(@)x[…]}`・`${x[1][…]}`・`${${x}[…]}` も。外側の ${…} の添字の中も含む):
        #   引用の外なら、対の中の置換を読む。二重引用符の中なら、添字の中の引用符で閉じの探し方が変わる
        #   (`"${x['}"'$(cmd)'"']}"` は cmd を実行する) ので、読まない
        #
        # 演算子を見分けられない形は、対の中も読む (中の置換を読み落とさない側)
        plain_squote = quoted and self.zsh
        if quoted:
            squote_static = self._pattern_operator(self.i)
        else:
            squote_static = not (self._substring_operator(self.i)
                                 or (self.zsh and self._has_subscript_or_flags(self.i)))
        scan = _PARAM_ZSH_RE if self.zsh else _PARAM_RE
        children: list[Part] = []
        closed = False
        braces = 0
        sub = 0   # この ${…} の中で開いた添字の括弧の数 (zsh だけ数える)
        while self.i < self.n:
            m = scan.search(s, self.i, self.n)
            if not m:
                self.i = self.n
                break
            self.i = m.start()
            c = s[self.i]
            if c == "}":
                self.i += 1
                if braces:
                    braces -= 1
                    continue
                if sub:
                    # zsh: 添字の括弧が開いたままの `}`。zsh は `]` まで添字として読むことがあり、閉じの位置が
                    # 決まらない (`"${x[}"'$(cmd)'"]}"` は cmd を実行する)。読まない
                    self.stop()
                    break
                closed = True
                break
            if c == "{":
                # zsh は ${…} の中の `{` と `}` の対応を数える。bash は最初の `}` で閉じる
                self.i += 1
                if self.zsh:
                    braces += 1
            elif c == "[":
                self.i += 1
                sub += 1
                self._zsub += 1
            elif c == "]":
                self.i += 1
                if sub:
                    sub -= 1
                    self._zsub -= 1
            elif c == "\\":
                self.i = min(self.i + 2, self.n)
            elif c in "'\"" and quoted and self._zsub:
                self.stop()
                break
            elif c == "'":
                if plain_squote:
                    self.i += 1
                else:
                    k = s.find("'", self.i + 1, self.n)
                    if k < 0:
                        self.mark(UNCLOSED_QUOTE, self.i)
                        self.i = self.n
                        break
                    if not squote_static or self._zsub:
                        children.extend(self._children(self.i + 1, k))
                        if self.stopped:
                            break
                    self.i = k + 1
            elif c == '"':
                children.extend(p for p in self._dquote() if p.kind not in STATIC_KINDS)
            elif c == "$":
                got = self._dollar(quoted)
                if got:
                    children.extend(got)
            elif c == "`":
                children.append(self._backtick(quoted))
        self._zsub -= sub
        self.depth -= 1
        if not closed and not self.stopped:
            self.mark(UNCLOSED_CONSTRUCT, start)
        return Part("param", Span(start, min(self.i, self.N)), None, quoted, None, tuple(children))

    def _pattern_operator(self, i: int) -> bool:
        """位置 i から `名前`・`!名前`・`名前[添字]` が続き、その直後が前後を削る演算子 (`#`・`%`) か。"""
        s = self.s
        n = self.n
        if i < n and s[i] == "!":
            i += 1
        m = _PARAM_HEAD_RE.match(s, i, n)
        if not m:
            return False
        j = m.end()
        if j < n and s[j] == "[":
            j = self._bracket_end(j + 1) + 1   # 対応は入力全体で 1 回だけ数えてある (1 つの `${` ごとに走査しない)
            if j <= 0:
                return False
        return j < n and s[j] in "#%"

    def _after_name(self, i: int) -> int:
        """位置 i からの `名前`・`!名前`・`名前[添字]` の直後の位置。名前が無ければ -1。"""
        s = self.s
        n = self.n
        if i < n and s[i] == "!":
            i += 1
        m = _PARAM_HEAD_RE.match(s, i, n)
        if not m:
            return -1
        j = m.end()
        if j < n and s[j] == "[":
            j = self._bracket_end(j + 1) + 1
            if j <= 0:
                return -1
        return j

    def _substring_operator(self, i: int) -> bool:
        """名前の直後が `:` で、その次が既定値の演算子 (`-`・`=`・`?`・`+`) でないか (部分文字列の形)。"""
        j = self._after_name(i)
        return 0 <= j < self.n - 1 and self.s[j] == ":" and self.s[j + 1] not in "-=?+"

    def _has_subscript_or_flags(self, i: int) -> bool:
        """zsh の `${(flags)…}` か、名前の直後に添字 `[` がある形か。"""
        s = self.s
        n = self.n
        if i < n and s[i] == "(":
            return True
        while i < n and s[i] in "#!^=~+":
            i += 1
        m = _PARAM_HEAD_RE.match(s, i, n)
        return m is not None and m.end() < n and s[m.end()] == "["

    def _ansi_c(self, open_len: int = 2) -> Part:
        s = self.s
        start = self.i
        j = start + open_len
        buf: list[str] = []
        static = True
        while j < self.n:
            c = s[j]
            if c == "'":
                self.i = j + 1
                return Part("ansi_c", Span(start, j + 1), "".join(buf) if static else None)
            if c == "\\" and j + 1 < self.n:
                e = _ANSI_SIMPLE.get(s[j + 1])
                if e is None:
                    static = False   # \x41・\101・\u… などは、シェルごとの読みの差があるので値を決めない
                else:
                    buf.append(e)
                j += 2
            else:
                buf.append(c)
                j += 1
        self.mark(UNCLOSED_QUOTE, start)
        self.i = self.n
        return Part("ansi_c", Span(start, self.n), None)

    def _subst(self, kind: str, open_len: int, quoted: bool) -> Part:
        """`$(…)`・`<(…)`・`>(…)`・`=(…)` の中身を読む。heredoc は置換ごとに閉じる。"""
        start = self.i
        if not self._enter():
            return Part(kind, Span(start, self.N), None, quoted)
        saved, self.heredocs = self.heredocs, []
        groups, self.groups = self.groups, 0
        if self.zsh:
            self.i += open_len
            body = self._list(_CLOSE_PAREN)
            self._close_scope()
            if self.i < self.n and self.s[self.i] == ")":
                self.i += 1
            elif not self.stopped:
                self.stop(UNCLOSED_CONSTRUCT)
        else:
            # bash 3.2 は、先に括弧と引用符を数えて閉じを決め、その中身を後から読む
            self._scan_depth = 0
            end = self._bash_subst_end(self.i + open_len)
            if end < 0:
                self.stop(TOO_DEEP if self._scan_depth > MAX_DEPTH else UNCLOSED_CONSTRUCT)
                body = None
            else:
                save_n = self.n
                self.i += open_len
                self.n = end
                body = self._list(_NONE)
                self._close_scope()
                if not self.stopped:
                    self.n = save_n
                    self.i = end + 1
        self.heredocs = saved
        self.groups = groups
        self.depth -= 1
        return Part(kind, Span(start, min(self.i, self.N)), None, quoted, body)

    def _bash_subst_end(self, j: int) -> int:
        """bash 3.2 が `$(` の閉じを探すやり方で、閉じの `)` の位置を返す。見つからなければ -1。

        括弧・引用符・行頭や空白の後ろの `#` だけを数える。case の pattern の `)` や heredoc の本文の中の
        括弧と引用符も数えるので、そういう形では実際の構文より手前で閉じる。
        """
        s = self.s
        n = self.n
        depth = 1
        blank_before = True
        while j < n:
            c = s[j]
            if c == "\\":
                j += 2
                blank_before = False
                continue
            if c == "'":
                k = j + 1
                if j > 0 and s[j - 1] == "$":
                    while k < n and s[k] != "'":
                        k += 2 if s[k] == "\\" else 1
                    k = k if k < n else -1
                else:
                    k = s.find("'", k, n)
                if k < 0:
                    return -1
                j = k + 1
                blank_before = False
                continue
            if c == '"':
                j = self._bash_dq_end(j + 1)
                if j < 0:
                    return -1
                blank_before = False
                continue
            if c == "`":
                j = self._bash_bt_end(j + 1)
                if j < 0:
                    return -1
                blank_before = False
                continue
            if c == "#" and blank_before:
                k = s.find("\n", j, n)
                if k < 0:
                    return -1
                j = k
                continue
            if c == "(":
                depth += 1
            elif c == ")":
                depth -= 1
                if depth == 0:
                    return j
            blank_before = c == " " or c == "\t" or c == "\n"
            j += 1
        return -1

    def _bash_dq_end(self, j: int) -> int:
        """二重引用符の中身の先頭 j から、閉じの `"` の次の位置を返す。"""
        s = self.s
        n = self.n
        while j < n:
            m = _BASH_DQ_RE.search(s, j, n)
            if not m:
                return -1
            j = m.start()
            c = s[j]
            if c == '"':
                return j + 1
            if c == "\\":
                j += 2
            elif c == "`":
                j = self._bash_bt_end(j + 1)
                if j < 0:
                    return -1
            elif s.startswith("$(", j):
                self._scan_depth += 1
                if self._scan_depth > MAX_DEPTH:
                    return -1   # 入れ子が深すぎる (数えた深さは戻さず、呼び側が too-deep にする)
                k = self._bash_subst_end(j + 2)
                if k < 0:
                    return -1
                self._scan_depth -= 1
                j = k + 1
            else:
                j += 1
        return -1

    def _bash_bt_end(self, j: int) -> int:
        s = self.s
        while True:
            m = _BT_RE.search(s, j, self.n)
            if not m:
                return -1
            if s[m.start()] == "`":
                return m.end()
            j = m.start() + 2

    def _backtick(self, quoted: bool) -> Part:
        s = self.s
        start = self.i
        j = start + 1
        escaped = False
        while True:
            m = _BT_RE.search(s, j, self.n)
            if not m:
                self.mark(UNCLOSED_QUOTE, start)
                self.i = self.n
                return Part("backtick", Span(start, self.n), None, quoted)
            if s[m.start()] == "\\":
                # backtick の中で外れるバックスラッシュは、`$`・backtick・`\` の前 (二重引用符の中では `"` の前も) だけ
                nxt = s[m.start() + 1] if m.start() + 1 < self.n else ""
                if nxt and (nxt in "$`\\" or (quoted and nxt == '"')):
                    escaped = True
                j = m.start() + 2
                continue
            j = m.start()
            break
        if escaped:
            # バックスラッシュを外してから読み直す形 (入れ子の backtick など) は読まない
            self.mark(UNREAD_BODY, start + 1, j)
            self.i = j + 1
            return Part("backtick", Span(start, j + 1), None, quoted)
        if not self._enter():
            return Part("backtick", Span(start, self.N), None, quoted)
        save_n = self.n
        saved, self.heredocs = self.heredocs, []
        groups, self.groups = self.groups, 0
        self.i, self.n = start + 1, j
        body = self._list(_NONE)
        self._close_scope()
        self.heredocs = saved
        self.groups = groups
        self.depth -= 1
        if not self.stopped:
            self.n = save_n
            self.i = j + 1
        return Part("backtick", Span(start, j + 1), None, quoted, body)

    # --- 演算子 ---------------------------------------------------------------------------

    def _op(self) -> str | None:
        """いまの位置の演算子。語かリダイレクトの始まりなら None、入力の終わりなら空文字列。"""
        if self.i >= self.n:
            return ""
        s = self.s
        i = self.i
        c = s[i]
        if c == ";":
            if s.startswith(";;", i):
                return ";;&" if s.startswith(";;&", i) and not self.zsh else ";;"
            if s.startswith(";&", i):
                return ";&"
            if self.zsh and s.startswith(";|", i):
                return ";|"
            return ";"
        if c == "&":
            if s.startswith("&&", i):
                return "&&"
            if s.startswith("&>", i):
                return "&>"
            if self.zsh and (s.startswith("&|", i) or s.startswith("&!", i)):
                return "&|"
            return "&"
        if c == "|":
            if s.startswith("||", i):
                return "||"
            if s.startswith("|&", i):
                return "|&"
            return "|"
        if c == "\n" or c == "(" or c == ")":
            return c
        return None

    # --- リストとパイプライン -------------------------------------------------------------

    def _list(self, stop: frozenset) -> List:
        items: list[AndOr] = []
        top = self.depth == 0
        while not self.stopped:
            self._blanks_nl()
            if self.i >= self.n:
                break
            if top:
                self.top_start = self.i
            op = self._op()
            if op is None:
                if self._at_closer(stop):
                    break
            elif op == ")":
                if ")" not in stop:
                    self.stop()
                break
            elif op in _CASE_TERMS:
                if ";;" not in stop:
                    self.stop()
                break
            elif op == ";":
                if self.zsh:
                    self.i += 1   # zsh は空のコマンドを許す
                    continue
                self.stop()
                break
            elif op != "(" and op != "&>":
                self.stop()
                break
            item = self._and_or(stop)
            if item is None:
                break
            items.append(item)
            if item.terminator == "" and not self.stopped:
                # 区切りなしで続けられるのは、閉じ (`)`・予約語・case の区切り) だけ
                self._blanks()
                if self.i < self.n:
                    op = self._op()
                    if op is None:
                        if not self._at_closer(stop):
                            self.stop()
                        break
                    if op != ")" and op not in _CASE_TERMS and op != "\n":
                        self.stop()
                        break
        return List(tuple(items))

    def _at_closer(self, stop: frozenset) -> bool:
        """いまの位置の語が、リストを閉じる予約語か。閉じてはいけない予約語なら止まる。"""
        c = self.s[self.i]
        if self.zsh and c == "}":
            if "}" not in stop:
                self.stop()
            return True
        if c not in "tefd}":
            return False   # 閉じの予約語 (then・elif・else・esac・fi・do・done・`}`) の頭文字ではない
        w = self._peek_word()
        if self.stopped:
            return True
        t = w.bare if w is not None else None
        if t is None:
            return False
        if t in stop:
            return True
        if t in _CLOSERS:
            self.stop()
            return True
        return False

    def _and_or(self, stop: frozenset) -> AndOr | None:
        start = self.i
        first = self._pipeline(stop)
        if first is None:
            return None
        rest: list[tuple[str, Pipeline]] = []
        term = ""
        end = min(self.i, self.N)
        while not self.stopped:
            self._blanks()
            op = self._op()
            if op == "&&" or op == "||":
                self.i += 2
                self._blanks_nl()
                p = self._pipeline(stop)
                if p is None:
                    self.stop()
                    break
                rest.append((op, p))
                end = min(self.i, self.N)
                continue
            if op == ";":
                self.i += 1
                term = ";"
                end = self.i
            elif op == "&":
                self.i += 1
                term = "&"
                end = self.i
            elif op == "&|":
                self.i += 2
                term = "&"
                end = self.i
            elif op == "\n":
                term = "\n"
            break
        return AndOr(first, tuple(rest), term, Span(start, end))

    def _pipeline(self, stop: frozenset) -> Pipeline | None:
        start = self.i
        negated = timed = False
        while not self.stopped:
            self._blanks()
            if self._op() is not None or self.s[self.i] not in "!t":
                break
            w = self._peek_word()
            t = w.bare if w is not None else None
            if t == "!":
                if negated:
                    self.stop()   # `! !` はどちらのシェルも構文エラーにする
                    break
                self._take_word()
                negated = True
            elif t == "time" and not timed and (self.zsh or not negated):
                # bash 3.2 は `!` の後ろの `time` を予約語として読まない
                self._take_word()
                timed = True
                if not self.zsh:
                    self._blanks()
                    if self._op() is None:
                        w2 = self._peek_word()
                        if w2 is not None and w2.bare == "-p":
                            self._take_word()
            else:
                break
        if self.stopped:
            return None
        cmds: list[Simple | Compound] = []
        c = self._command(stop)
        if c is None:
            if (negated or timed) and not self.stopped:
                return Pipeline((), negated, timed, Span(start, self.i))
            return None
        cmds.append(c)
        while not self.stopped:
            self._blanks()
            op = self._op()
            if op != "|" and op != "|&":
                break
            if op == "|&" and not self.zsh:
                self.stop()   # bash 3.2 に `|&` は無い
                break
            self.i += len(op)
            self._blanks_nl()
            if self.zsh and not timed and self.i < self.n and self.s[self.i] == "t" and self._op() is None:
                # zsh はパイプラインの途中でも `time` を予約語として読む。ただし 1 つのパイプラインに 1 回だけで、
                # 2 つ目からはコマンド語になる (`time a | time b` は外部コマンドの time を起動する)
                w = self._peek_word()
                if self.stopped:
                    break
                if w is not None and w.bare == "time":
                    self._take_word()
                    timed = True
                    self._blanks()
                    if self.i >= self.n or self._op() is not None:
                        self.stop()
                        break
            c = self._command(stop, False)
            if c is None:
                self.stop()
                break
            cmds.append(c)
        return Pipeline(tuple(cmds), negated, timed, Span(start, min(self.i, self.N)))

    # --- コマンド -------------------------------------------------------------------------

    def _command(self, stop: frozenset, first: bool = True) -> Simple | Compound | None:
        self._blanks()
        if self.i >= self.n:
            return None
        s = self.s
        op = self._op()
        if op == "(":
            if s.startswith("((", self.i):
                end = self._arith_end(self.i + 2)
                if end >= 0:
                    return self._arith_command(end)
            if self.zsh and _ANON_FN_RE.match(s, self.i, self.n):
                self.stop()   # zsh の無名関数 `() { … }`
                return None
            return self._subshell()
        if op is not None and op != "&>":
            return None
        if op is None:
            if self.zsh and s[self.i] == "{" and not _FD_VAR_RE.match(s, self.i, self.n):
                return self._group()
            if not _ASSIGN_RE.match(s, self.i, self.n) and (self.zsh or not _NAME_LB_RE.match(s, self.i, self.n)):
                w = self._peek_word()
                if self.stopped:
                    return None
                t = w.bare if w is not None else None
                if t == "!" and not first:
                    self.stop()   # `!` はパイプラインの先頭にしか置けない
                    return None
                if t is not None:
                    if t == "{":
                        return self._group()
                    handler = _COMPOUND.get(t)
                    if handler is not None:
                        return getattr(self, handler)()
                    if self.zsh and t in _ZSH_RESERVED:
                        self.stop()   # zsh だけの構文 (repeat・foreach など) は読まない
                        return None
                    if t in _CLOSERS:
                        if t not in stop:
                            self.stop()
                        return None
                if w is not None and w.value is not None and self._funcdef_ahead(w):
                    return self._function(w)
        return self._simple()

    def _funcdef_ahead(self, w: Word) -> bool:
        s = self.s
        j = w.span.end
        while j < self.n and (s[j] == " " or s[j] == "\t"):
            j += 1
        return j < self.n and s[j] == "(" and _ANON_FN_RE.match(s, j, self.n) is not None

    def _redirects(self) -> tuple[Redirect, ...]:
        out: list[Redirect] = []
        while not self.stopped:
            self._blanks()
            if self.i >= self.n:
                break
            r = self._try_redirect(True)
            if r is None:
                break
            out.append(r)
        return tuple(out)

    def _expect(self, word: str) -> bool:
        """リストを読み終えた位置に、閉じの予約語があれば読み進める。無ければ止まる。"""
        if self.stopped:
            return False
        if self.i < self.n:
            if word == "}" and self.zsh:
                if self.s[self.i] == "}":
                    self.i += 1
                    return True
            elif self._op() is None:
                w = self._peek_word()
                if w is not None and w.bare == word:
                    self._take_word()
                    return True
        self.stop(UNCLOSED_CONSTRUCT)
        return False

    def _compound(self, kind: str, start: int, bodies, words=(), name: str | None = None) -> Compound:
        redirects = self._redirects()
        return Compound(kind, tuple(bodies), tuple(words), redirects, Span(start, min(self.i, self.N)), name)

    def _subshell(self) -> Compound:
        start = self.i
        if not self._enter():
            return Compound("subshell", (), (), (), Span(start, self.N))
        self.i += 1
        groups, self.groups = self.groups, 0
        body = self._list(_CLOSE_PAREN)
        self.groups = groups
        self.depth -= 1
        if self.i < self.n and self.s[self.i] == ")":
            self.i += 1
        elif not self.stopped:
            self.stop(UNCLOSED_CONSTRUCT)
        return self._compound("subshell", start, (body,))

    def _brace_body(self) -> List:
        self.i += 1
        self.groups += 1
        body = self._list(_CLOSE_BRACE)
        self.groups -= 1
        self._expect("}")
        return body

    def _group(self) -> Compound:
        start = self.i
        if not self._enter():
            return Compound("group", (), (), (), Span(start, self.N))
        bodies = [self._brace_body()]
        if self.zsh and not self.stopped:
            self._blanks()
            if self.i < self.n and self._op() is None:
                w = self._peek_word()
                if w is not None and w.bare == "always":
                    self._take_word()
                    self._blanks()
                    if self.i < self.n and self.s[self.i] == "{":
                        bodies.append(self._brace_body())
                    else:
                        self.stop()
        self.depth -= 1
        return self._compound("group", start, bodies)

    def _if(self) -> Compound:
        start = self.i
        self._take_word()
        if not self._enter():
            return Compound("if", (), (), (), Span(start, self.N))
        bodies = [self._list(_STOP_THEN)]
        ok = self._expect("then")
        while ok:
            bodies.append(self._list(_STOP_IF_BODY))
            if self.stopped:
                break
            w = self._peek_word() if self.i < self.n and self._op() is None else None
            t = w.bare if w is not None else None
            if t == "elif":
                self._take_word()
                bodies.append(self._list(_STOP_THEN))
                ok = self._expect("then")
                continue
            if t == "else":
                self._take_word()
                bodies.append(self._list(_STOP_FI))
            self._expect("fi")
            break
        self.depth -= 1
        return self._compound("if", start, bodies)

    def _while(self) -> Compound:
        start = self.i
        kind = self._take_word().bare
        if not self._enter():
            return Compound(kind, (), (), (), Span(start, self.N))
        bodies = [self._list(_STOP_DO)]
        if self._expect("do"):
            bodies.append(self._list(_STOP_DONE))
            self._expect("done")
        self.depth -= 1
        return self._compound(kind, start, bodies)

    def _do_group(self) -> List | None:
        self._blanks_nl()
        if self.stopped or self.i >= self.n:
            self.stop(UNCLOSED_CONSTRUCT)
            return None
        if self._op() is None:
            if self.zsh and self.s[self.i] == "{":
                return self._brace_body()
            w = self._peek_word()
            t = w.bare if w is not None else None
            if t == "do":
                self._take_word()
                body = self._list(_STOP_DONE)
                self._expect("done")
                return body
            if t == "{":
                return self._brace_body()
        self.stop()
        return None

    def _for(self) -> Compound:
        s = self.s
        start = self.i
        kind = self._take_word().bare
        if not self._enter():
            return Compound(kind, (), (), (), Span(start, self.N))
        self._blanks()
        words: list[Word] = []
        name = None
        if kind == "for" and s.startswith("((", self.i):
            at = self.i
            end = self._arith_end(at + 2)
            if end < 0:
                self.stop()
            else:
                parts = self._children(at + 2, end)
                words.append(Word(Span(at, end + 2), (Part("arith", Span(at, end + 2), None, False, None, parts),)))
                if not self.stopped:
                    self.i = end + 2
        else:
            w = self._take_word() if self._op() is None else None
            if w is None:
                self.stop()
            else:
                name = w.value
                self._blanks_nl()
                w2 = self._peek_word() if self.i < self.n and self._op() is None else None
                if w2 is not None and w2.bare == "in":
                    self._take_word()
                    while not self.stopped:
                        self._blanks()
                        if self._op() is not None:
                            break
                        ww = self._take_word()
                        if ww is None:
                            break
                        words.append(ww)
        body = None
        if not self.stopped:
            self._blanks()
            if self._op() == ";":
                self.i += 1
            body = self._do_group()
        self.depth -= 1
        return self._compound(kind, start, (body,) if body is not None else (), words, name)

    def _case(self) -> Compound:
        start = self.i
        self._take_word()
        if not self._enter():
            return Compound("case", (), (), (), Span(start, self.N))
        self._blanks()
        words: list[Word] = []
        bodies: list[List] = []
        subject = self._take_word() if self._op() is None else None
        if subject is None:
            self.stop()
        else:
            words.append(subject)
            self._blanks_nl()
            w = self._peek_word() if self.i < self.n and self._op() is None else None
            if w is None or w.bare != "in":
                self.stop()
            else:
                self._take_word()
                self._case_clauses(words, bodies)
        self.depth -= 1
        return self._compound("case", start, bodies, words)

    def _case_clauses(self, words: list[Word], bodies: list[List]) -> None:
        while not self.stopped:
            self._blanks_nl()
            if self.i >= self.n:
                self.stop(UNCLOSED_CONSTRUCT)
                return
            op = self._op()
            if op is None:
                w = self._peek_word()
                if w is not None and w.bare == "esac":
                    self._take_word()
                    return
            elif op == "(":
                self.i += 1
            else:
                self.stop()
                return
            while not self.stopped:
                self._blanks()
                pw = self._take_word() if self._op() is None else None
                if pw is None:
                    self.stop()
                    return
                words.append(pw)
                self._blanks()
                if self._op() != "|":
                    break
                self.i += 1
            if self.stopped:
                return
            if self._op() != ")":
                self.stop()
                return
            self.i += 1
            bodies.append(self._list(_STOP_CASE))
            if self.stopped:
                return
            op = self._op()
            if op in _CASE_TERMS:
                if op != ";;" and not self.zsh:
                    self.stop()   # bash 3.2 に `;&` と `;;&` は無い
                    return
                self.i += len(op)

    def _function_kw(self) -> Compound:
        s = self.s
        start = self.i
        self._take_word()
        names: list[Word] = []
        while not self.stopped:
            self._blanks()
            if self.i >= self.n or self._op() is not None:
                break
            if self.zsh and s[self.i] == "{":
                break
            w = self._peek_word()
            if w is None or w.bare == "{":
                break
            self._take_word()
            names.append(w)
        if not self.stopped and (not names or (len(names) != 1 and not self.zsh)):
            self.stop()
        if not self.stopped and self._op() == "(":
            m = _ANON_FN_RE.match(s, self.i, self.n)
            if m:
                self.i = m.end()
            else:
                self.stop()
        return self._function_body(start, names[0].value if names else None)

    def _function(self, w: Word) -> Compound:
        start = self.i
        self._take_word()
        self._blanks()
        m = _ANON_FN_RE.match(self.s, self.i, self.n)
        self.i = m.end()
        return self._function_body(start, w.value)

    def _function_body(self, start: int, name: str | None) -> Compound:
        if not self._fn_marked:
            self._fn_marked = True
            self.mark(ALIAS_OR_FUNCTION, start)
        if self.stopped or not self._enter():
            return Compound("function", (), (), (), Span(start, self.N), name)
        self._blanks_nl()
        body = self._command(_NONE)
        self.depth -= 1
        bodies: tuple[List, ...] = ()
        if body is None:
            self.stop()
        else:
            if isinstance(body, Simple) and not self.zsh:
                self.stop()   # bash の関数の本体は複合コマンドだけ
            pl = Pipeline((body,), False, False, body.span)
            bodies = (List((AndOr(pl, (), "", body.span),)),)
        return Compound("function", bodies, (), (), Span(start, min(self.i, self.N)), name)

    def _cond(self) -> Compound:
        s = self.s
        start = self.i
        self._take_word()
        words: list[Word] = []
        while not self.stopped:
            self._blanks_nl()
            if self.i >= self.n:
                self.stop(UNCLOSED_CONSTRUCT)
                break
            c = s[self.i]
            if c in "()&|<>;" and not (
                    not self.zsh and (c == "<" or c == ">") and s.startswith("(", self.i + 1)):
                # bash は `[[ ]]` の中でも `<(…)`・`>(…)` をプロセス置換として実行する (zsh は構文エラー)
                self.i += 1
                continue
            w = self._take_word()
            if w is None:
                self.i += 1
                continue
            if w.bare == "]]":
                break
            words.append(w)
        return self._compound("cond", start, (), words)

    def _arith_command(self, end: int) -> Compound:
        start = self.i
        parts = self._children(start + 2, end)
        if not self.stopped:
            self.i = end + 2
        word = Word(Span(start, end + 2), (Part("arith", Span(start, end + 2), None, False, None, parts),))
        return self._compound("arith", start, (), (word,))

    # --- 単純コマンド ---------------------------------------------------------------------

    def _simple(self) -> Simple | None:
        s = self.s
        start = self.i
        assigns: list[Assignment] = []
        words: list[Word] = []
        redirs: list[Redirect] = []
        end = start
        while not self.stopped:
            self._blanks()
            if self.i >= self.n:
                break
            op = self._op()
            if op is not None and op != "&>":
                if op != "(":
                    break
                if (words and words[-1].span.end == self.i and s[self.i - 1] == "="
                        and words[0].value in _DECL):
                    words[-1] = self._array_arg(words[-1])   # `declare X=(a b)`
                    end = min(self.i, self.N)
                    continue
                self.stop()   # 語の後ろの `(`: bash は構文エラー、zsh は glob として読む
                break
            r = self._try_redirect(bool(words))
            if r is not None:
                redirs.append(r)
                end = self.i
                continue
            if self.stopped:
                break
            if not words:
                m = _ASSIGN_RE.match(s, self.i, self.n)
                if m:
                    assigns.append(self._assignment(self.i, m.group(1), m.group(2) is not None, m.group(3), m.end()))
                    end = min(self.i, self.N)
                    continue
                if self.zsh:
                    if _NAME_LB_RE.match(s, self.i, self.n):
                        # zsh の `名前[…]=値` で、添字に引用符・空白・置換がある形。添字は算術として読まれ、
                        # `'…'` の中の置換も実行される (`x['$(cmd)']=1`)。この形は読まない
                        self.stop()
                        break
                else:
                    m = _NAME_LB_RE.match(s, self.i, self.n)
                    if m:
                        got = self._bash_subscript(m)
                        if got is None:
                            break
                        if isinstance(got, Assignment):
                            assigns.append(got)
                        else:
                            words.append(got)
                        end = min(self.i, self.N)
                        continue
            if self.zsh and s[self.i] == "}" and (self.i + 1 >= self.n or s[self.i + 1] in _META):
                if not self.groups:
                    self.stop()   # zsh は対応する `{` の無い `}` を構文エラーにする
                break   # zsh は引数の位置の `}` でグループを閉じる
            w = self._take_word()
            if w is None:
                if self.i < self.n:
                    self.stop()
                break   # bash は末尾のバックスラッシュを捨てる
            if not words:
                if self.zsh and assigns and w.bare is not None and (
                        w.bare in _COMPOUND or w.bare in _CLOSERS or w.bare == "{"):
                    self.stop()   # zsh は代入の後ろの予約語を構文エラーにする
                    break
            elif (w.value is not None and (not self.zsh or words[0].value in _DECL)
                  and _ARG_TILDE_RE.match(s, w.span.start, w.span.end)):
                # bash は引数でも、代入の形をした語の `=` や `:` の後ろの `~` を展開する。
                # zsh が展開するのは、export などの宣言の引数だけ
                w = Word(w.span, w.parts + (Part("tilde", Span(w.span.end, w.span.end)),))
            words.append(w)
            end = min(self.i, self.N)
        if not (assigns or words or redirs):
            self.stop()
            return None
        if words:
            if words[0].value is None:
                self.marks.append(Mark(DYNAMIC_COMMAND, words[0].span))
            elif words[0].value == "alias" and not self._fn_marked:
                self._fn_marked = True
                self.mark(ALIAS_OR_FUNCTION, start)
            for w in words[1:]:
                if w.value is None:
                    self.marks.append(Mark(DYNAMIC_WORD, w.span))
        elif self.zsh and redirs and not assigns:
            # zsh はコマンド語の無いリダイレクトで NULLCMD (cat など) を起動する
            self.marks.append(Mark(DYNAMIC_COMMAND, Span(start, end)))
        for r in redirs:
            if r.target is not None and r.heredoc is None and r.target.value is None:
                self.marks.append(Mark(DYNAMIC_WORD, r.target.span))
        return Simple(tuple(assigns), tuple(words), tuple(redirs), Span(start, end))

    def _try_redirect(self, after_word: bool) -> Redirect | None:
        s = self.s
        n = self.n
        i = j = self.i
        fd = None
        c = s[j]
        if "0" <= c <= "9":
            k = j + 1
            while k < n and "0" <= s[k] <= "9":
                k += 1
            # zsh が fd として読むのは 1 桁だけ
            if k < n and (s[k] == "<" or s[k] == ">") and (not self.zsh or k - j == 1):
                fd = s[j:k]
                j = k
            elif self.zsh and k - j == 1 and s.startswith("&>", k):
                fd = s[j:k]   # zsh は 1 桁の数字 + `&>` も、数字を fd として読む (bash は引数にする)
                j = k
            else:
                return None
        elif c == "{" and self.zsh:
            m = _FD_VAR_RE.match(s, j, n)
            if not m:
                return None
            if not after_word:
                self.stop()   # zsh はコマンド語の前の `{name}>` を構文エラーにする
                return None
            fd = m.group()
            j = m.end()
            while s[j] in " \t" or s.startswith("\\\n", j):
                j += 2 if s[j] == "\\" else 1   # zsh は `{name}` とリダイレクトの間の空白と行の継続を許す
        c = s[j]
        if c == "&":
            if not s.startswith("&>", j) or (fd is not None and not (self.zsh and len(fd) == 1)):
                return None
        elif c != "<" and c != ">":
            return None
        elif j + 1 < n and s[j + 1] == "(":
            if fd is None:
                return None   # プロセス置換で始まる語
            self.stop()
            return None
        for op in self.redir_ops:
            if s.startswith(op, j):
                break
        else:
            return None
        self.i = j + len(op)
        self._blanks()
        if not self.zsh and (op == ">&" or op == "<&") and self.i < n and s[self.i] == "-":
            # bash は `>&`・`<&` の後ろの `-` を 1 字の字句にする (fd を閉じる)。続く文字は次の語になる
            # (`cmd >&---opt` の引数は `--opt`)
            target = Word(Span(self.i, self.i + 1), (Part("literal", Span(self.i, self.i + 1), "-"),))
            self.i += 1
        else:
            target = self._take_word() if self.i < n and self._op() is None else None
        if target is None:
            self.stop()
            return None
        heredoc = None
        if op == "<<" or op == "<<-":
            raw = s[target.span.start:target.span.end]
            delim = "".join(p.text if p.text is not None else s[p.span.start:p.span.end] for p in target.parts)
            heredoc = Heredoc(delim, delim != raw, op == "<<-", Span(self.i, self.i), False, ())
            self.heredocs.append(heredoc)
        return Redirect(fd, op, target, heredoc, Span(i, min(self.i, self.N)))

    def _bash_subscript(self, m: re.Match) -> Assignment | Word | None:
        """bash 3.2 の、コマンド語より前の `名前[` で始まる語。代入か、1 つの語を返す。読めなければ止まって None。

        bash はこの位置で `[` に対応する `]` までを、空白・記号・改行を含めて 1 つの語として読む
        (引用符と置換は飛ばして対応を取る)。その後、引用符を見ずに数えた対応の `]` の直後が `=` か `+=` なら
        代入になる。2 つの数え方が食い違う形 (`X['a]'b]=1`) は読まない。
        """
        s = self.s
        n = self.n
        start = self.i
        lb = m.end() - 1
        depth = 1
        extra = 0          # 飛ばした範囲 (引用符・置換・エスケープ) の中の `[` と `]` の差し引き
        mismatch = False
        j = lb + 1
        while True:
            mm = _SUBSCRIPT_RE.search(s, j, n)
            if not mm:
                self.stop(UNCLOSED_CONSTRUCT)
                return None
            j = mm.start()
            c = s[j]
            if c == "[":
                depth += 1
                j += 1
                continue
            if c == "]":
                depth -= 1
                if depth == 0:
                    break
                if depth + extra <= 0:
                    mismatch = True
                j += 1
                continue
            if c == "\\":
                k = min(j + 2, n)
            elif c == "'":
                k = s.find("'", j + 1, n)
                k = k + 1 if k >= 0 else -1
            elif c == '"':
                k = self._bash_dq_end(j + 1)
            elif c == "`":
                k = self._bash_bt_end(j + 1)
            elif s.startswith("$(", j):
                self._scan_depth = 0
                k = self._bash_subst_end(j + 2)
                k = k + 1 if k >= 0 else -1
            elif s.startswith("${", j):
                k = s.find("}", j + 2, n)
                k = k + 1 if k >= 0 else -1
            else:
                k = j + 1
            if k < 0:
                self.stop(UNCLOSED_CONSTRUCT)
                return None
            if "]" in s[j:k] or "[" in s[j:k]:
                for q in range(j, k):
                    if s[q] == "[":
                        extra += 1
                    elif s[q] == "]":
                        extra -= 1
                        if depth + extra <= 0:
                            mismatch = True
            j = k
        if mismatch or extra:
            self.stop()   # 引用符を見る数え方と見ない数え方が食い違う
            return None
        parts = self._children(lb + 1, j)
        if self.stopped:
            return None
        sub = Part("arith", Span(lb, j + 1), None, False, None, parts)
        self.i = j + 1
        op = "+=" if s.startswith("+=", self.i) else "=" if s.startswith("=", self.i) else None
        if op is not None and self.i + len(op) <= n:
            return self._assignment(start, m.group()[:-1], True, op, self.i + len(op), sub if parts else None)
        # 代入ではない: `名前[…]` と、それに続く文字が 1 つのコマンド語になる
        rest = self._word() if self.i < n and s[self.i] not in _META else None
        if self.stopped:
            return None
        end = min(self.i, self.N)
        head = Part("glob", Span(start, j + 1), None, False, None, parts)
        return Word(Span(start, end), (head,) + (rest.parts if rest is not None else ()))

    def _assignment(self, start: int, name: str, indexed: bool, op: str, after: int,
                    subscript: Part | None = None) -> Assignment:
        self.i = after
        if self.i < self.n and self.s[self.i] == "(":
            elements = self._array_elements()
            if not self.zsh and self.i < self.n and self.s[self.i] not in _META:
                self._word()   # bash は `)` に続く文字を同じ語として読む (`a=(1 2)#` の `#` は comment にならない)
            end = min(self.i, self.N)
            if subscript is not None:
                elements = (Word(subscript.span, (subscript,)),) + elements
            self.marks.append(Mark(DYNAMIC_WORD, Span(start, end)))
            return Assignment(name, op, indexed, None, elements, Span(start, end))
        w = self._word(True)
        end = min(self.i, self.N)
        if w is None:
            w = Word(Span(end, end), ())
        if subscript is not None:
            # 添字の中の置換をたどれるように、値の語の先頭に添字の部品を置く (値は静的に決まらない扱いになる)
            w = Word(Span(subscript.span.start, end), (subscript,) + w.parts)
        if w.parts and w.value is None:
            self.marks.append(Mark(DYNAMIC_WORD, Span(start, end)))
        return Assignment(name, op, indexed, w, (), Span(start, end))

    def _array_elements(self) -> tuple[Word, ...]:
        if not self._enter():
            return ()
        self.i += 1
        out: list[Word] = []
        while not self.stopped:
            self._blanks_nl()
            if self.i >= self.n:
                self.stop(UNCLOSED_CONSTRUCT)
                break
            op = self._op()
            if op == ")":
                self.i += 1
                break
            if op is not None:
                self.stop()
                break
            w = self._take_word()
            if w is None:
                self.stop()
                break
            out.append(w)
        self.depth -= 1
        return tuple(out)

    def _array_arg(self, prev: Word) -> Word:
        at = self.i
        elements = self._array_elements()
        end = min(self.i, self.N)
        inner = tuple(p for w in elements for p in w.parts)
        return Word(Span(prev.span.start, end), prev.parts + (Part("array", Span(at, end), None, False, None, inner),))
