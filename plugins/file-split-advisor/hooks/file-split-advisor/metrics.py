#!/usr/bin/env python3
"""純粋関数: テキスト → 数値メトリクス。ファイルシステムアクセスなし。

``compute()`` の第一引数 ``loaded`` は ``source.LoadedFile`` 相当
(``.text: str`` / ``.lines: list[str]``) を期待するダックタイピングで、
source.py への型依存は意図的に持たない (I/O 境界と純粋関数の分離を保つため)。
"""
from __future__ import annotations

import ast
import re
import warnings
from dataclasses import dataclass
from pathlib import Path

from language import is_vague_filename

# 定義宣言の行頭キーワード。ES modules の主流形 (`export function` /
# `export default function` / `async function`)、Rust (`pub fn` / `impl` /
# `trait`)、Kotlin (`fun` / `object`)、TypeScript/Go (`type`) を含む。
#
# 末尾の否定先読みは「宣言ではない位置に現れた同じ綴り」を 2 系統除外する。
#
# 1. ``:`` / ``?:`` — オブジェクトリテラル/インタフェースのプロパティ名。
#    `type` / `enum` / `class` は TypeScript の
#    ``{ type: string; enum?: string[] }`` のようなプロパティ名として頻出し、
#    これを数えると宣言の少ないデータ定義ファイルで def_count が水増しされる
#    (実コーパスで 1 → 37 に膨らむ fixture を観測した)
# 2. ``.`` / ``(`` / ``[`` — 識別子として使われた行頭のキーワード。
#    ``object.keys(x)`` (JS) / ``impl.run()`` / ``type(x)`` (Python の組み込み)
#    / ``fun(x)`` はいずれも宣言ではないのに旧版は定義として数えていた
#    (マージ前レビューの指摘)
#
# 宣言側は必ず ``type Foo = ...`` のように識別子が続くため、キーワード直後の
# これらの記号だけを弾けば分離できる。Go の ``interface{}`` / ``struct{}``
# (型リテラル) は ``{`` が続くのでこの否定先読みには掛からず、従来どおり
# 数える。
#
# 1 の ``?`` の前後の空白は ``\s*(?:\?\s*)?`` と書く。0.6.7 までの
# ``\s*\??\s*`` は ``?`` の無い行で ``\s*`` が 2 つ並び、キーワードの後ろに
# 空白が長く続く行で照合の時間が空白の長さの 2 乗になった (空白 70,000 個の
# 1 行で hook の時間切れの 5 秒を超える)。当たる字面は同じ。
_DEF_KEYWORDS_RE = re.compile(
    r"^\s*"
    r"(?:export\s+(?:default\s+)?)?"
    r"(?:declare\s+)?"
    r"(?:abstract\s+)?"
    r"(?:pub(?:\([^)]*\))?\s+)?"  # Rust: pub / pub(crate)
    r"(?:async\s+)?"
    r"(?:def|class|function|func|fn|fun|interface|struct|enum|trait|impl|type|object)"
    r"\b(?!\s*(?:\?\s*)?:)(?!\s*[.(\[])"
)

# Go のレシーバ付きメソッド宣言 (``func (s *Server) Handle(``)。上の否定先読み
# ``(?!\s*[.(\[])`` は ``func`` の直後の ``(`` も弾くため、別の分岐で数える
# (0.6.5)。数えるのは「レシーバの括弧 → メソッド名 → 仮引数の ``(`` か型引数の
# ``[``」の並びだけ。
#
# **行頭にインデントを許さない**。Go のメソッド宣言はパッケージ直下にしか
# 書けず、gofmt は常に 1 桁目に置く。インデントを許すと、関数リテラルの継続行
# (``\tfunc(x int) List[int] {`` のように戻り型が型引数を持つ形) まで数える。
# ``func(w http.ResponseWriter, r *http.Request) {`` のような関数リテラルは、
# 閉じ括弧の後が名前ではないので 1 桁目にあっても当たらない。レシーバの括弧は
# 空を許さない (Go のレシーバは必ず型を持つ)。
_GO_METHOD_DEF_RE = re.compile(r"^func\s*\(\s*[^()\s][^()]*\)\s*([A-Za-z_]\w*)\s*[\[(]")

# アロー関数の仮引数の括弧の後ろ: 戻り型注釈 (省略可) と ``=>``。
#
# 戻り型注釈に許すのは ``=`` / 括弧 / 波括弧 / ``;`` を含まない字面だけ —
# ``Promise<void>`` や ``Record<string, number>`` のようなジェネリックは通り、
# オブジェクト型 (``{ a: number }``) や関数型 (``(x) => y``) は通らない。
#
# 空白は注釈の**前**にだけ置く。注釈の字面は空白も含むので、注釈の後ろにも
# ``\s*`` を置く書き方 (0.6.7 まで) では、空白が長く続いて ``=>`` の無い行で
# 照合の時間が空白の長さの 2 乗になった (空白 8,000 個で 0.04 秒、2MB の行なら
# 推定 40 分)。どちらの書き方も当たる字面は同じ (注釈の後ろの空白は注釈の字面に
# 含まれる)。
_ARROW_RETURN_TAIL = r"\s*(?::[^=(){};]*)?=>"

# `const foo = (a, b) => {` 形のアロー関数。**矢印が右辺の最上位**であること
# を要求する — `=` と `=>` の間に許すのは仮引数リスト (括弧で囲まれた 1 組、
# 入れ子なし) か識別子 1 個だけ。これを緩めると
# `const total = arr.reduce((acc, x) => acc + x, 0)` のような「アロー関数を
# 引数に取る呼び出し」まで定義として数え、def_count がコーパス全体で膨らむ。
#
# パラメータ括弧と `=>` の間には**戻り型注釈**を許す
# (`const parse = (x: Input): Output => …`)。これを許さないと TypeScript で
# 戻り型を書いたアロー関数が 1 件も数えられない (マージ前レビューの指摘)。
# 注釈の形は ``_ARROW_RETURN_TAIL`` を参照。曖昧な形を弾いて「数えない」側に
# 倒す。先頭の `<T>` (ジェネリック仮引数) も同じ理由で入れ子なしの 1 組だけ許す。
_ARROW_DEF_RE = re.compile(
    r"^\s*(?:export\s+)?(?:const|let|var)\s+\w+\s*(?::[^=]*)?=\s*"
    r"(?:async\s+)?"
    r"(?:<[^<>()]*>\s*)?"
    r"(?:\([^()]*\)|\w+)" + _ARROW_RETURN_TAIL
)

# 仮引数を折り返したアロー関数の 1 行目。行末が仮引数の括弧で終わる代入行で、
# 末尾の形は 2 通り:
#
# 1. ``(`` — Prettier が 80 桁を超えたシグネチャを折り返した形
#    (``export const f = async (``、0.6.7)
# 2. ``({`` — オブジェクト引数 1 個を括弧に寄せた形
#    (``export const C = ({`` → ``}: Props) => {``、0.6.8)。React の
#    コンポーネントを Prettier で整形した普通の出力。group(1) が ``{``
#
# この行だけでは括弧の式 (``const total = (\n  a + b\n) * 2;`` /
# ``const x = ({\n  a: 1,\n});``) と区別できないので、``_is_wrapped_arrow_def`` が
# 後続の行で対応する閉じ括弧 (2 は閉じ波括弧) を探し、それが行頭にあって
# ``=>`` (戻り型注釈を挟んでよい) が続くときだけ定義として数える。
# 代入の左辺と ``async`` / ジェネリック仮引数の形は ``_ARROW_DEF_RE`` と同じ。
_WRAPPED_ARROW_OPEN_RE = re.compile(
    r"^\s*(?:export\s+)?(?:const|let|var)\s+\w+\s*(?::[^=]*)?=\s*"
    r"(?:async\s+)?"
    r"(?:<[^<>()]*>\s*)?"
    r"\((\{)?\s*$"
)
# 1 の閉じ行。対応する閉じ括弧の位置から当てる。
_WRAPPED_ARROW_CLOSE_RE = re.compile(r"\)" + _ARROW_RETURN_TAIL)
# 2 の閉じ行。対応する閉じ波括弧の位置から当てる。閉じ波括弧と ``)`` の間に
# 許すのは、引数の型注釈 (字面の制限は戻り型注釈と同じ。``Props`` /
# ``ComponentProps<"button">`` は通り、``Props & { a: 1 }`` は通らない) と、
# 引数全体の既定値 (Prettier が括弧に寄せるのと同じ ``{}`` か識別子 1 個) だけ。
# ``});`` / ``}).a`` / ``}) as T`` のような式は ``=>`` が続かないので数えない。
# 型注釈が複数行のオブジェクト型 (``}: {`` → ``  a: string;`` → ``}) => {``) の
# ときは、``_is_wrapped_arrow_def`` が型注釈の閉じ行にこの形を当てる (0.6.9)。
_HUGGED_ARROW_CLOSE_RE = re.compile(
    r"\}\s*(?::[^=(){};]*)?"
    r"(?:=\s*(?:\{\}|[A-Za-z_$][\w$]*))?"
    r"\)" + _ARROW_RETURN_TAIL
)
# 閉じ括弧を探す行数。仮引数 1 個につき 1 行が普通なので、これを超える
# シグネチャは数えない側に倒す。
_WRAPPED_ARROW_MAX_LINES = 30

# 制御フロー密度に数える語。どの言語でも同じ綴りが同じ意味で使われる基本集合。
_BASE_CONTROL_FLOW_KEYWORDS = (
    "if",
    "for",
    "while",
    "switch",
    "case",
    "catch",
    "except",
)

# 言語固有の分岐・繰り返し・例外構文。汎用集合に入れると別言語で誤検出する
# (JavaScript の ``str.match(...)``、Go 以外での ``select``) ため、
# ``detect_language`` の結果で絞る。未登録の言語は基本集合のみ。
_LANGUAGE_CONTROL_FLOW_KEYWORDS: dict[str, tuple[str, ...]] = {
    "python": ("elif", "try"),
    # ``elsif`` は ``elif`` と同じ位置づけの語で、落とすと Ruby の if/elsif
    # 連鎖だけが数えられない歪みが残る。``when`` は Ruby の ``case`` 式の
    # 分岐節で、``case`` だけ数えて ``when`` を落とすと分岐の本数が
    # 数えられない (マージ前レビューの指摘)。
    "ruby": ("elsif", "unless", "until", "rescue", "when"),
    "rust": ("match", "loop"),
    "kotlin": ("when",),
    "go": ("select",),
}

# 文の先頭でだけ数える語。Python の ``match`` は soft keyword で、
# ``re.match(...)`` / ``m.match(...)`` という呼び出し形が同じ綴りで頻出する
# ため、行内一致にすると正規表現を使うだけのファイルが高密度に見える。
# Rust の ``match`` は ``let x = match y {`` のように行中に来るのが普通なので
# そちらは行内一致のまま残す。
_LANGUAGE_CONTROL_FLOW_STATEMENT_KEYWORDS: dict[str, tuple[str, ...]] = {
    "python": ("match",),
}

# 文頭限定の語に付ける否定先読み。文頭でも ``match = re.match(...)`` (代入)
# ・``match(x)`` (呼び出し) ・``match.group(0)`` ・``match[0]`` は制御フロー
# ではなく、soft keyword を普通の変数名として使っているだけなので弾く
# (マージ前レビューの指摘)。
#
# ただし ``(`` を無条件に弾くと ``match (value):`` (subject を括弧で囲む形) と
# ``match (a, b):`` (tuple subject) という正当な match 文まで落ちる。文なら
# 行が ``:`` で終わるので、**行末が ``:`` のときだけ ``(`` を許す**
# (マージ前レビューの指摘)。``match(x)`` のような呼び出しは行末が ``:`` に
# ならないため引き続き除外される。行末コメントは呼び出し前にマスクされて
# 空白になっているため ``[ \t]*$`` で足りる。
_STATEMENT_KEYWORD_SUFFIX = (
    r"(?!\s*[=.\[])"  # match = ... / match.group(0) / match[0]
    r"(?:(?!\s*\()|(?=[^\n]*:[ \t]*$))"  # match(x) は呼び出し / match (x): は文
)

_CONTROL_FLOW_RE_CACHE: dict[str, re.Pattern] = {}


def _control_flow_re(language: str) -> re.Pattern:
    cached = _CONTROL_FLOW_RE_CACHE.get(language)
    if cached is not None:
        return cached
    words = _BASE_CONTROL_FLOW_KEYWORDS + _LANGUAGE_CONTROL_FLOW_KEYWORDS.get(language, ())
    alternatives = [r"\b(?:" + "|".join(words) + r")\b"]
    statement_words = _LANGUAGE_CONTROL_FLOW_STATEMENT_KEYWORDS.get(language, ())
    if statement_words:
        alternatives.append(
            r"^\s*(?:" + "|".join(statement_words) + r")\b" + _STATEMENT_KEYWORD_SUFFIX
        )
    compiled = re.compile("|".join(alternatives), re.MULTILINE)
    _CONTROL_FLOW_RE_CACHE[language] = compiled
    return compiled


# 行コメント記号。``#`` を C 系に適用すると ``#if`` / ``#include`` のような
# プリプロセッサ指令まで消えるため、言語ごとに分ける。
_SLASH_COMMENT_LANGUAGES = frozenset(
    {
        "javascript",
        "typescript",
        "javascriptreact",
        "typescriptreact",
        "java",
        "csharp",
        "kotlin",
        "dart",
        "go",
        "rust",
        "php",
        "swift",
        "c",
        "cpp",
        "objectivec",
        "scala",
        "groovy",
        "zig",
        "vue",
        "svelte",
    }
)

_HASH_COMMENT_LANGUAGES = frozenset(
    {
        "python",
        "ruby",
        "shell",
        "perl",
        "r",
        "elixir",
        "julia",
        "nim",
        "powershell",
        "php",  # `//` と `#` の両方が行コメント
    }
)

_OTHER_LINE_COMMENTS: dict[str, tuple[str, ...]] = {
    "lua": ("--",),
    "haskell": ("--",),
    "clojure": (";",),
    "erlang": ("%",),
}

# ``/* ... */`` を持つ言語 (= `//` 行コメントを持つ言語と同じ集合)。
_BLOCK_COMMENT_LANGUAGES = _SLASH_COMMENT_LANGUAGES

# 三重引用符の複数行文字列を持つ言語と、その区切り記号 (言語別)。
#
# 0.5.0 までは python / elixir だけを対象にし、区切り記号も 2 種固定だった。
# Kotlin / C# (raw string) / Swift / Julia / Groovy にも ``"""..."""`` が
# あり、対象外だとマスクが最初の改行で止まって**文字列の中の行頭 if / for が
# 制御フロー密度に数えられる** (大きな SQL / doc 文字列を持つファイルで宣言的
# 緩和が外れ、誤った分割助言が出る)。言語ごとに実在する区切り記号だけを
# 登録する — Julia に ``'''`` は無く、単一引用符は文字リテラルなので、全言語
# 一律の 2 種固定にはしない。
_TRIPLE_QUOTE_DELIMITERS_BY_LANGUAGE: dict[str, tuple[str, ...]] = {
    "python": ('"""', "'''"),
    "elixir": ('"""', "'''"),
    "kotlin": ('"""',),
    "csharp": ('"""',),
    "swift": ('"""',),
    "julia": ('"""',),
    "groovy": ('"""',),
}

# **改行を跨ぐ**文字列リテラルの引用符。JS/TS のテンプレートリテラルと Go の
# raw string はバッククォートで囲まれ、複数行に跨るのが普通の書き方
# (SQL・HTML・GraphQL の埋め込み等)。行内で閉じる前提のパターンで扱うと
# マスクが最初の改行で止まり、残りの本文にある ``if`` / ``for`` / ``while``
# で始まる散文行が制御フローとして数えられていた (マージ前レビューの指摘)。
# 三重引用符と同じ扱いにする。
_MULTILINE_STRING_DELIMITERS: dict[str, tuple[str, ...]] = {
    "javascript": ("`",),
    "typescript": ("`",),
    "javascriptreact": ("`",),
    "typescriptreact": ("`",),
    "vue": ("`",),
    "svelte": ("`",),
    "go": ("`",),
}

# 行内で閉じる文字列リテラルの引用符。既定は ``'`` と ``"``。
#   - rust: ``'`` はライフタイム注釈 (``&'a str``) で使われ、文字列として
#     扱うと閉じ引用符を探して行末まで飲み込む。``"`` のみに絞る
_DEFAULT_STRING_DELIMITERS = ("'", '"')
_STRING_DELIMITERS: dict[str, tuple[str, ...]] = {
    "rust": ('"',),
}

_NOISE_RE_CACHE: dict[str, re.Pattern | None] = {}


def _line_comment_prefixes(language: str) -> tuple[str, ...]:
    prefixes: list[str] = []
    if language in _SLASH_COMMENT_LANGUAGES:
        prefixes.append("//")
    if language in _HASH_COMMENT_LANGUAGES:
        prefixes.append("#")
    prefixes.extend(_OTHER_LINE_COMMENTS.get(language, ()))
    return tuple(prefixes)


def _noise_re(language: str) -> re.Pattern | None:
    """コメント・文字列リテラルにマッチする正規表現 (言語別、なければ None)。

    交替の順序が意味を持つ: 複数行のもの → 単一行の文字列 → 行コメント。
    正規表現は左から順に位置を進めるため、文字列の中の ``//`` は文字列側の
    交替に先に飲まれ、コメントの中の引用符はコメント側に飲まれる。
    """
    if language in _NOISE_RE_CACHE:
        return _NOISE_RE_CACHE[language]

    parts: list[str] = []
    multiline_delimiters: tuple[str, ...] = ()
    multiline_delimiters += _TRIPLE_QUOTE_DELIMITERS_BY_LANGUAGE.get(language, ())
    multiline_delimiters += _MULTILINE_STRING_DELIMITERS.get(language, ())
    for delim in multiline_delimiters:
        escaped = re.escape(delim)
        # 本体は「エスケープされた 1 文字」か「区切り記号でもバックスラッシュ
        # でもない 1 文字」。前者を先に置くことで ``\` `` (テンプレートリテラル
        # 内のエスケープされたバッククォート) を閉じ区切りと誤認しない — 誤認
        # すると本当の閉じ記号が「新しい未終端文字列の開始」になり、以降の
        # コードが全部マスクされる (マージ前レビューの指摘)。
        #
        # 後者から ``\`` を除くのは**必須**。両方の交替が同じ位置 (``\``) で
        # 開始できると、閉じ記号を持たない長い文字列で交替の組み合わせが指数
        # 爆発し、``re.sub`` が事実上停止する (minify 済み bundle で実測: 実
        # コーパス走査が 1 ファイルで 3 分以上 CPU 100% のまま返らなくなった)。
        body = rf"(?:\\[\s\S]|(?!{escaped})[^\\])"
        # 閉じられていない複数行文字列は「そこから先すべて」を文字列とみなす。
        parts.append(rf"{escaped}{body}*{escaped}|{escaped}{body}*")
    if language in _BLOCK_COMMENT_LANGUAGES:
        parts.append(r"/\*[\s\S]*?\*/|/\*[\s\S]*")
    for delim in _STRING_DELIMITERS.get(language, _DEFAULT_STRING_DELIMITERS):
        escaped = re.escape(delim)
        # 改行を含まない = 閉じ忘れの引用符が次行以降を巻き込まない。
        parts.append(rf"{escaped}(?:\\.|[^{escaped}\\\n])*{escaped}?")
    for prefix in _line_comment_prefixes(language):
        parts.append(re.escape(prefix) + r"[^\n]*")

    compiled = re.compile("|".join(parts)) if parts else None
    _NOISE_RE_CACHE[language] = compiled
    return compiled


def _blank_noise(match: re.Match) -> str:
    """マッチ部分を同じ長さの空白に置き換える (改行だけ残す)。

    長さと改行位置を保つことで、置換後のテキストを ``splitlines()`` しても
    元のテキストと行数・行の対応が変わらない。
    """
    return "".join("\n" if ch == "\n" else " " for ch in match.group())


def mask_comments_and_strings(text: str, language: str) -> str:
    """コメント・文字列リテラルを空白に潰したテキストを返す。

    既知の限界: ``<!-- -->`` (vue/svelte のテンプレート)、Ruby の
    ``=begin/=end``、JavaScript の正規表現リテラル中の引用符は扱わない。
    三重引用符は ``_TRIPLE_QUOTE_DELIMITERS_BY_LANGUAGE`` に登録した言語の、
    登録した区切り記号だけを見る (Java の text block、Groovy の ``'''``、C# の
    引用符 4 個以上の raw string は対象外)。三重引用符とバッククォート
    (テンプレートリテラル / Go の raw string) は改行を跨いで潰すため、対になる
    閉じ記号を持たない 1 個 (正規表現リテラルの中に現れたバッククォート等) が
    あるとそこから先すべてを文字列とみなす。
    改行を跨ぐ文字列でも ``\\`` に続く 1 文字は区切りとして扱わないため、
    バックスラッシュをエスケープ記号として扱わない Go の raw string が
    ``\\`` で終わる (``` `\\d+\\` ```) と閉じ記号を見失う。
    いずれも「本来コードである部分まで潰す」方向の誤りに倒れるため、
    制御フロー密度は過小評価側に寄る (= 通知が減る側 = advisory hook の
    fail-open 方向)。
    """
    pattern = _noise_re(language)
    if pattern is None:
        return text
    return pattern.sub(_blank_noise, text)

# 行頭に来る import 文の形。**大文字小文字を区別する** — IGNORECASE だと
# docstring や行頭の英文 ("Use the following helper ..." / "Import the module
# ...") が import 行として数えられる。代わりに、大文字で始まるのが正規の
# 綴りである PowerShell の `Import-Module` だけ明示的に列挙する。
_IMPORT_HINT_RE = re.compile(
    r"^\s*("
    r"import\b"
    r"|from\b.*\bimport\b"
    # C# / PowerShell (using namespace ...)。同じ綴りで import ではない形を
    # 3 つ除外する (いずれもマージ前レビューの指摘):
    #   1. ``using (var conn = ...)`` — リソース解放ブロックの using **文**
    #   2. ``using var connection = ...`` — C# 8 の using **宣言** (括弧なし)
    #   3. ``using resource = getResource();`` — TypeScript 5.2 の明示的
    #      リソース管理宣言
    # 3 は C# の using エイリアス (``using Alias = Namespace.Type;``) と字面が
    # 重なるため、``=`` の右辺が名前空間修飾された型名 (呼び出しを含まない)
    # かどうかで分ける。右辺に ``(`` があれば式 = 宣言とみなして除外する。
    r"|use\s"  # Rust / PHP
    r"|require_relative\b|require\b"  # Ruby
    r"|Import-Module\b"  # PowerShell
    r"|#include\b"
    r")"
)

# 行頭とは限らない CommonJS の require 呼び出し
# (``const fs = require('fs')`` / ``import x = require('y')``)。
#
# メンバ呼び出し (``loader.require('x')``) を除外する — CommonJS の require は
# 常に素の識別子で、``.`` に続く同じ綴りは別物のメソッドである
# (マージ前レビューの指摘)。
_REQUIRE_CALL_RE = re.compile(r"(?<![\w$.])require\s*\(")

# ``using`` を import として見る言語。C# の ``using Namespace;`` /
# ``using static`` / ``using Alias = Namespace.Type;`` に限る。全言語に
# 適用すると C++ の型エイリアス (``using Client = http::Client;``) を
# import 行として分類し、名前空間の語で import_diversity を水増ししていた
# (マージ前レビューの指摘)。using 文 (``using (``) と using 宣言
# (``using var`` / ``using x = expr()``) は従来どおり除外する。
_USING_IMPORT_RE = re.compile(
    r"^\s*using\b(?!\s*\()(?!\s+var\b)(?!\s+\w+\s*=[^;\n]*\()"
)
_USING_IMPORT_LANGUAGES = frozenset({"csharp"})

# ``require(`` を import として見る言語。CommonJS を持つ JS/TS 系に限る
# — 全言語に適用すると Python の ``schema.require(requests)`` のような
# 同じ綴りのメソッド呼び出しまで import 行として分類していた
# (マージ前レビューの指摘)。Ruby の ``require 'foo'`` は行頭形なので
# ``_IMPORT_HINT_RE`` 側が拾う。
_REQUIRE_CALL_LANGUAGES = frozenset(
    {
        "javascript",
        "typescript",
        "javascriptreact",
        "typescriptreact",
        "vue",
        "svelte",
    }
)

# ``import (`` / ``from x import (`` のような括弧付き import ブロックの継続行を
# 何行まで追うか。閉じ括弧を見失ったときにファイル全体を import 扱いしない
# ための安全弁。
_IMPORT_BLOCK_MAX_LINES = 100

# 波括弧を折り返した ES の named import (``import {`` / ``import type {`` /
# ``import React, {``) の 1 行目。モジュール名は閉じ行 (``} from 'react';``) に
# あるので、1 行目だけを import 行として扱うとカテゴリが 1 つも立たない
# (0.6.6 で修正)。行末コメントを落とした後の行に当て、``{`` の後ろに ``}`` が
# 無いときだけブロックの始まりとみなす。
#
# ``export { … } from '…'`` (再 export) は対象にしない。1 行で書いた形も
# import 行として数えていないので、折り返した形だけ数えると書き方で結果が割れる。
_ES_BRACE_IMPORT_OPEN_RE = re.compile(r"^\s*import\s+(?:type\s+)?(?:[\w$]+\s*,\s*)?\{[^}]*$")
# 上のブロックの閉じ行。ブロックは ``}`` を含む最初の行で終わり、その行が
# ``} from '…'`` の形のときだけ import 行として yield する。
_ES_BRACE_IMPORT_CLOSE_RE = re.compile(r"^[^}]*\}\s*from\s*['\"]")
# 折り返した named import を追う言語 (CommonJS の ``require(`` と同じ JS/TS 系)。
# Scala の ``import a.{`` のような別言語の波括弧は追わない。
_ES_BRACE_IMPORT_LANGUAGES = frozenset(
    {
        "javascript",
        "typescript",
        "javascriptreact",
        "typescriptreact",
        "vue",
        "svelte",
    }
)

# import 文を分類する 7 カテゴリのキーワード辞書。「うっかり露出予防」と同種の
# ヒューリスティックであり、完全な import resolver ではない (既知の限界)。
IMPORT_CATEGORY_KEYWORDS: dict[str, tuple[str, ...]] = {
    "network": (
        "http",
        "https",
        "fetch",
        "axios",
        "requests",
        "socket",
        "grpc",
        "urllib",
        "okhttp",
        "retrofit",
        "websocket",
        "websockets",
        "httpx",
        "aiohttp",
        "urllib3",
        # AWS SDK。S3 (ストレージ) / DynamoDB (DB) にも使われるため排他的な
        # 分類ではないが、実体はどれも HTTP API クライアントなので network に
        # 寄せる。
        "boto3",
        "net/http",
        "reqwest",
    ),
    "db": (
        "sql",
        "mongo",
        "mongodb",
        "redis",
        "postgres",
        "postgresql",
        "mysql",
        "sqlite",
        "prisma",
        "sequelize",
        "typeorm",
        "gorm",
        "dynamodb",
        "firestore",
        "database/sql",
    ),
    "ui": (
        "react",
        "vue",
        "angular",
        "svelte",
        "widget",
        "component",
        "swiftui",
        "uikit",
        "compose",
        "flutter/material",
        "flutter/widgets",
        "tkinter",
        "pyqt",
        "pyside",
    ),
    "logging": (
        "logging",
        "logger",
        "sentry",
        "winston",
        "slf4j",
        "zap",
        "log4j",
        "loguru",
    ),
    "testing": (
        "pytest",
        "unittest",
        "jest",
        "junit",
        "mocha",
        "chai",
        "testing",
        "mock",
        "rspec",
        "xctest",
    ),
    "auth": (
        "auth",
        "jwt",
        "oauth",
        "passport",
        "session",
        "credential",
        "keycloak",
    ),
    "filesystem": (
        "pathlib",
        "os.path",
        "filesystem",
        "shutil",
        "ioutil",
        "glob",
        "'fs'",
        '"fs"',
        "node:fs",
        "fs/promises",
    ),
}


def _compile_category_patterns() -> dict[str, re.Pattern]:
    patterns = {}
    for category, keywords in IMPORT_CATEGORY_KEYWORDS.items():
        escaped = [re.escape(k) for k in keywords]
        pattern = r"(?<![A-Za-z0-9_])(?:" + "|".join(escaped) + r")(?![A-Za-z0-9_])"
        patterns[category] = re.compile(pattern, re.IGNORECASE)
    return patterns


_CATEGORY_PATTERNS = _compile_category_patterns()


@dataclass(frozen=True)
class TopLevelDef:
    """トップレベル定義 1 件の名前と占有行数。

    ``span`` の意味は言語で異なる (0.5.0):

    - Python: AST の ``end_lineno - lineno + 1`` (正確な行数)
    - それ以外: **次のトップレベル定義の開始行までの距離** (概算)。パーサを
      持たないため、定義の間にある空行・モジュールレベルの文も含まれる
    """

    name: str
    start_line: int
    span: int


# メモに載せる「大きい定義」の候補として保持する上限。表示側 (message.py) は
# さらに絞る。20,000 行 (source.load_text の安全弁) のファイルでも定義数が
# 上限を超えることは実質ないが、生成物のような病的な入力で dataclass が
# 肥大化しないための歯止め。
TOP_LEVEL_DEF_CAP = 50

# import カテゴリごとに保持する「一致した語」の上限 (メモの ``import クラスタ``
# 表示用)。カテゴリ判定自体 (``import_category_count``) には影響しない。
IMPORT_MODULE_SAMPLE_CAP = 6


@dataclass(frozen=True)
class Metrics:
    line_count: int
    def_count: int
    import_category_count: int
    import_categories: tuple[str, ...]
    control_flow_density: float
    vague_filename: bool
    # 0.5.0 追加。**判定 (judge.py) には一切使わない** — メモに分割候補の境界を
    # 示すための表示専用フィールド。既定値を持たせているのは、既存の呼び出し
    # 側・テストが位置引数/キーワードで組み立てた Metrics をそのまま使える
    # ようにするため。
    top_level_defs: tuple[TopLevelDef, ...] = ()
    # (カテゴリ名, 一致した語のタプル) の列。``import_categories`` と同じ順序。
    import_modules: tuple[tuple[str, tuple[str, ...]], ...] = ()


def count_defs_python(text: str) -> int | None:
    """AST で FunctionDef/AsyncFunctionDef/ClassDef を再帰的にカウント。

    構文解析できない場合は None (呼び出し側が generic regex にフォールバックする)。

    ``ast.parse`` は無効なエスケープシーケンス (``"\\d"`` 等) を含む文字列
    リテラルに対して Python 3.12+ で ``SyntaxWarning`` を stderr に出す。この
    hook は毎回の Write/Edit で呼ばれる (debounce で emit が抑制される場合も
    判定自体は毎回走る) ため、抑制しないと編集のたびに stderr が汚れる。判定
    結果には影響しないため ``catch_warnings`` で無条件に抑制する。
    """
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            tree = ast.parse(text)
    except (SyntaxError, RecursionError, ValueError):
        return None
    count = 0
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            count += 1
    return count


def top_level_defs_python(text: str) -> tuple[TopLevelDef, ...] | None:
    """AST のモジュール直下の定義を ``(name, start_line, span)`` で返す。

    ``count_defs_python`` と違い **再帰しない** — メモに示したいのは「どの
    定義群を切り出す候補があるか」であり、ネストした内部関数は分割単位に
    ならないため。構文解析できない場合は ``None`` (呼び出し側が正規表現に
    フォールバックする)。
    """
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            tree = ast.parse(text)
    except (SyntaxError, RecursionError, ValueError):
        return None
    found: list[TopLevelDef] = []
    for node in tree.body:
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            continue
        end = getattr(node, "end_lineno", None) or node.lineno
        found.append(
            TopLevelDef(name=node.name, start_line=node.lineno, span=end - node.lineno + 1)
        )
        if len(found) >= TOP_LEVEL_DEF_CAP:
            break
    return tuple(found)


# ``_DEF_KEYWORDS_RE`` / ``_ARROW_DEF_RE`` に一致した行から定義名を取り出す。
# キーワード直後の識別子 (``class UserService`` / ``fn parse_line``) と、
# 代入形の左辺 (``const buildIndex = (x) => …``) の 2 形のみ。名前が取れない
# 行 (無名関数式等) は候補にしない。
_DEF_NAME_RE = re.compile(
    r"\b(?:def|class|function|func|fn|fun|interface|struct|enum|trait|impl|type|object)"
    r"\s+([A-Za-z_$][\w$]*)"
)
_ASSIGNED_DEF_NAME_RE = re.compile(r"\b(?:const|let|var)\s+([A-Za-z_$][\w$]*)")
# 定義キーワードの直後に来るが名前ではない語。``export default class extends X``
# のような無名定義で ``extends`` を名前として拾わないための除外集合
# (マージ前レビューの指摘)。
_NOT_A_DEF_NAME = frozenset(
    {"extends", "implements", "default", "for", "in", "of", "static", "new"}
)


def _bracket_profile(line: str, opener: str, closer: str) -> tuple[int, int]:
    """行の括弧 (``opener`` / ``closer`` の 1 組) の ``(増減, 走査中の最小値)``。

    行頭の深さを 0 とする。
    """
    if closer not in line:
        return line.count(opener), 0
    depth = lowest = 0
    for char in line:
        if char == opener:
            depth += 1
        elif char == closer:
            depth -= 1
            if depth < lowest:
                lowest = depth
    return depth, lowest


def _is_wrapped_arrow_def(
    lines: list[str], index: int, profiles: dict[tuple[str, int], tuple[int, int]]
) -> bool:
    """``lines[index]`` が仮引数を折り返したアロー関数の 1 行目か。

    1 行目の末尾の括弧 (``(``、``({`` なら ``{``) から深さを数え、深さが
    **最初に** 0 に戻る閉じ括弧が (1) ``_WRAPPED_ARROW_MAX_LINES`` 行以内にあり、
    (2) その行の行頭 (空白だけが前にある) にあり、(3) ``=>`` が続く (``(`` なら
    戻り型注釈、``({`` ならさらに引数の型注釈と既定値を挟んでよい) ときだけ真。
    括弧の式 (``) * 2;``)・呼び出しの式 (``);``)・オブジェクトの式 (``});``)・
    閉じを見つけられないものは数えない。

    ``({`` で、最初に 0 に戻る行が ``}: {`` だけのとき (分割代入に複数行の
    オブジェクト型注釈が続く形、0.6.9) は、同じ数え方のまま次に 0 に戻る行
    (型注釈の閉じ) まで読み進め、そこに同じ条件を当てる。読む範囲は開き行から
    ``_WRAPPED_ARROW_MAX_LINES`` 行のまま (型注釈の行も含めて数える)。

    行ごとの括弧の増減は ``profiles`` (``(数える開き括弧, 行番号)`` →
    ``_bracket_profile``) に覚えて使い回す。開き行が続く入力で同じ長い行を何度も
    文字単位で数えると、1 ファイルで秒単位かかる (2MB の括弧の行で実測 2 秒)。
    ``(`` と ``{`` で別々に覚えるので、1 行を数えるのは高々 2 回。

    文字列・コメントの中の括弧も数える (言語を受け取らない近似)。仮引数の
    既定値に ``')'`` / ``'}'`` のような文字列があると閉じ括弧の位置を誤るが、
    誤った位置は行頭にならないか ``=>`` が続かないので、数えない側に倒れる。
    例外は複数行にまたがる文字列 (テンプレートリテラルなど) とブロックコメントの
    中の閉じ括弧で、その行頭に ``) =>`` / ``}) =>`` / ``}: T) =>`` があると、式を
    定義に数えうる。
    """
    opened = _WRAPPED_ARROW_OPEN_RE.match(lines[index])
    if opened is None:
        return False
    if opened.group(1):
        opener, closer, close_re = "{", "}", _HUGGED_ARROW_CLOSE_RE
    else:
        opener, closer, close_re = "(", ")", _WRAPPED_ARROW_CLOSE_RE
    depth = 1
    annotated = False
    for offset in range(index + 1, min(len(lines), index + 1 + _WRAPPED_ARROW_MAX_LINES)):
        key = (opener, offset)
        profile = profiles.get(key)
        if profile is None:
            profile = profiles[key] = _bracket_profile(lines[offset], opener, closer)
        net, lowest = profile
        if depth + lowest > 0:
            # この行の中では深さが 0 に戻らない
            depth += net
            continue
        # この行で初めて 0 に戻る。それが行頭の閉じ括弧であるのは、深さ 1 で
        # 行頭 (空白の後) が閉じ括弧のときだけ。
        body = lines[offset].lstrip()
        if depth != 1:
            return False
        if not annotated and _opens_object_type_annotation(body):
            # ``}: {`` — 分割代入の閉じに、複数行のオブジェクト型注釈が続く。
            # この行の増減は 0 (深さ 1 → 0 → 1) なので、同じ数え方のまま型注釈の
            # 閉じまで読み進め、そこを分割代入の閉じとみなして同じ閉じ行の形を
            # 求める。型注釈は 1 個だけ (2 度目の ``}: {`` は数えない)。
            annotated = True
            continue
        if annotated and body[1:].lstrip()[:1] == ":":
            # 型注釈の閉じにさらに型注釈 (``}: Props) =>``) は書けない
            return False
        return bool(close_re.match(body))
    return False


def _opens_object_type_annotation(body: str) -> bool:
    """``body`` (行頭の空白を除いた行) が ``}: {`` だけでできているか。

    行頭の閉じ波括弧・``:``・開き波括弧の間と行末の空白だけを許す。型注釈の
    中身を同じ行に書いた形 (``}: { a: string }) =>``) や交差型
    (``}: Props & {``) は対象にしない。
    """
    if body[:1] != "}":
        return False
    rest = body[1:].lstrip()
    return rest[:1] == ":" and rest[1:].strip() == "{"


def _top_level_defs_generic(lines: list[str]) -> tuple[TopLevelDef, ...]:
    """インデントの無い定義行から ``(name, start_line, span)`` を近似する。

    ``span`` は**次のトップレベル定義の開始行までの距離**で、最後の定義は
    ファイル末尾まで。パーサを持たない言語で「大きい定義」を並べるための
    概算であり、定義の間にあるモジュールレベルの文も含まれる。
    """
    starts: list[tuple[str, int]] = []
    profiles: dict[tuple[str, int], tuple[int, int]] = {}
    for index, line in enumerate(lines):
        if not line[:1].strip():
            # 行頭が空白 (ネストした定義) か空行。トップレベルのみ見る。
            continue
        go_method = _GO_METHOD_DEF_RE.match(line)
        if go_method is not None:
            # 名前はメソッド名。``_DEF_NAME_RE`` に任せると、仮引数に
            # ``fn Handler`` のような語があるとそちらを名前として拾う。
            name = go_method.group(1)
        else:
            if not (
                _DEF_KEYWORDS_RE.match(line)
                or _ARROW_DEF_RE.match(line)
                or _is_wrapped_arrow_def(lines, index, profiles)
            ):
                continue
            match = _DEF_NAME_RE.search(line) or _ASSIGNED_DEF_NAME_RE.search(line)
            if match is None or match.group(1) in _NOT_A_DEF_NAME:
                continue
            name = match.group(1)
        starts.append((name, index + 1))
        # 上限より 1 件多く集める: 打ち切った最後の定義の ``span`` を「次の定義
        # まで」で出すには、その次の開始行が必要になる (1 件多く見ないと最後の
        # 定義だけファイル末尾までの長さになり、実際より大きく見える)。
        if len(starts) > TOP_LEVEL_DEF_CAP:
            break

    total = len(lines)
    found: list[TopLevelDef] = []
    for position, (name, start_line) in enumerate(starts[:TOP_LEVEL_DEF_CAP]):
        next_start = starts[position + 1][1] if position + 1 < len(starts) else total + 1
        found.append(
            TopLevelDef(name=name, start_line=start_line, span=max(1, next_start - start_line))
        )
    return tuple(found)


def _count_defs_generic(lines: list[str]) -> int:
    """行頭キーワード + アロー関数代入 + Go のメソッド宣言による近似カウント。

    アロー関数は仮引数を折り返した形とオブジェクト引数を括弧に寄せた形
    (``_is_wrapped_arrow_def``) も数える。
    Java/C# のメソッド宣言はアクセス修飾子と戻り値型から始まりキーワードを
    伴わないため、依然として拾えない (既知の限界)。
    """
    profiles: dict[tuple[str, int], tuple[int, int]] = {}
    return sum(
        1
        for index, line in enumerate(lines)
        if _DEF_KEYWORDS_RE.match(line)
        or _ARROW_DEF_RE.match(line)
        or _GO_METHOD_DEF_RE.match(line)
        or _is_wrapped_arrow_def(lines, index, profiles)
    )


def _strip_trailing_comment(text: str, language: str) -> str:
    """行コメント記号以降を落とす (import ブロックの閉じ括弧判定用の近似)。

    引用符の中の ``#`` / ``//`` も落としうるが、用途が閉じ括弧の検出に限られる
    ため、誤る方向は「ブロックを早く閉じる」= import 行を増やさない側に倒れる。
    """
    for prefix in _line_comment_prefixes(language):
        index = text.find(prefix)
        if index >= 0:
            text = text[:index]
    return text.rstrip()


def _iter_import_lines(lines: list[str], language: str):
    """import 行を列挙する (括弧付き import ブロックの継続行を含む)。

    Go の ``import ( ... )`` や Python の ``from x import ( ... )`` は、実際の
    モジュール名が継続行に書かれる。開き括弧で終わる import 行を見たら、
    対応する閉じ括弧までを import 行として扱う簡易ステートを持つ。
    閉じ括弧を見失ったときのために ``_IMPORT_BLOCK_MAX_LINES`` で打ち切る。

    閉じ括弧は**独立行 (``)``) と内容行の末尾 (``    b)``) の両方**で認識する。
    後者を見ていないと、``from x import (a, b)`` を折り返した実在の書き方で
    ブロックが閉じず、後続の最大 100 行が import 行として分類されていた
    (マージ前レビューの指摘)。内容行末尾の判定では**行末コメントを無視する**
    — ``    last_name)  # noqa`` のように閉じ括弧の後にコメントが続く形で
    ブロックが閉じないままだった (マージ前レビューの指摘)。

    **開き括弧の判定でも同じく行末コメントを無視する** —
    ``from deps import (  # grouped`` / ``import (  // grouped`` は
    ``endswith("(")`` を満たさず、継続行がまったく走査されずモジュール名が
    1 件も分類されなかった (マージ前レビューの指摘)。

    継続行のうち**コメントだけの行は yield しない** (0.6.0)。``// http
    clients`` のような見出しコメントを import 行として扱うと、カテゴリ辞書に
    一致する語 (``http``) からカテゴリが立ち ``import_category_count`` を
    水増しする。

    JS/TS 系では**波括弧を折り返した named import** も追う (0.6.6)。
    ``import {`` で始まり ``{`` が閉じていない行を見たら、``}`` を含む最初の行
    までをブロックとし、その行が ``} from '…'`` なら import 行として yield する。
    途中の名前の行 (``useState,``) は yield しない。ブロックの中の行は通常の
    判定にもそのまま通す — 閉じを見失った ``import {`` の後ろにある本物の
    import 行を、従来どおり拾うため (足すのは閉じ行だけ)。
    """
    block_remaining = 0
    brace_remaining = 0
    require_call_is_import = language in _REQUIRE_CALL_LANGUAGES
    using_is_import = language in _USING_IMPORT_LANGUAGES
    brace_import_is_tracked = language in _ES_BRACE_IMPORT_LANGUAGES
    for line in lines:
        stripped = line.strip()
        if brace_remaining > 0:
            brace_remaining -= 1
            code = _strip_trailing_comment(stripped, language)
            if "}" in code:
                brace_remaining = 0
                if _ES_BRACE_IMPORT_CLOSE_RE.match(code):
                    yield line
                    continue
        if block_remaining > 0:
            block_remaining -= 1
            if stripped.startswith(")"):
                block_remaining = 0
                continue
            code = _strip_trailing_comment(stripped, language)
            # **コメントのみの継続行は import 行ではない** (0.6.0)。Go の
            # ``import (`` ブロックや Python の ``from x import (`` ブロックに
            # 書かれる ``// http clients`` / ``# db drivers`` のような見出し
            # コメントを import 行として yield すると、その散文に含まれる語から
            # カテゴリが立ち ``import_category_count`` が水増しされる。
            if code:
                yield line
            if code.endswith(")"):
                block_remaining = 0
            continue
        if (
            _IMPORT_HINT_RE.match(line)
            or (require_call_is_import and _REQUIRE_CALL_RE.search(line))
            or (using_is_import and _USING_IMPORT_RE.match(line))
        ):
            yield line
            code = _strip_trailing_comment(stripped, language)
            if code.endswith("("):
                block_remaining = _IMPORT_BLOCK_MAX_LINES
            elif brace_import_is_tracked and _ES_BRACE_IMPORT_OPEN_RE.match(code):
                brace_remaining = _IMPORT_BLOCK_MAX_LINES


def _clean_module_token(token: str) -> str:
    """カテゴリ辞書に一致した字面を表示用に整える (引用符・行末記号を落とす)。

    辞書には ``'fs'`` / ``"fs"`` のように引用符込みのキーワードがあるため。
    """
    return token.strip("'\"`,;()[]{}<>").strip()


def _collect_import_categories(
    lines: list[str], language: str
) -> tuple[tuple[str, tuple[str, ...]], ...]:
    """import 行を走査し ``(カテゴリ名, 一致した語のタプル)`` を順序付きで返す。

    一致した語は ``IMPORT_CATEGORY_KEYWORDS`` の字面 (``requests`` /
    ``pathlib`` 等) をそのまま使う。多くは実際のモジュール名であり、メモの
    ``import クラスタ`` 表示で「どの依存がそのカテゴリを立てたか」を示すのに
    使う (0.5.0)。精密な import resolver ではないため、``http`` のような
    モジュール名でない語が混じることもある。

    カテゴリの集合と順序は 0.4.0 までと同一 — ``import_category_count`` /
    ``import_categories`` の値は変わらない (シグナル判定への影響なし)。
    """
    import_lines = list(_iter_import_lines(lines, language))
    if not import_lines:
        return ()
    # カテゴリの有無 (``matched``) は語の採取 (``samples``) と**独立に**記録する。
    # 表示用の整形 (``_clean_module_token``) の結果に関わらずカテゴリ集合が
    # 0.4.0 までと同一になることを保証するため — ここが変わると
    # ``import_category_count`` 経由で emit 判定が動いてしまう。
    matched: set[str] = set()
    samples: dict[str, list[str]] = {}
    for line in import_lines:
        for category, pattern in _CATEGORY_PATTERNS.items():
            collected = samples.setdefault(category, [])
            if category in matched and len(collected) >= IMPORT_MODULE_SAMPLE_CAP:
                continue
            for match in pattern.finditer(line):
                matched.add(category)
                token = _clean_module_token(match.group())
                lowered = token.lower()
                if not token or any(lowered == seen.lower() for seen in collected):
                    continue
                collected.append(token)
                if len(collected) >= IMPORT_MODULE_SAMPLE_CAP:
                    break
    return tuple(
        (category, tuple(samples.get(category, ())))
        for category in IMPORT_CATEGORY_KEYWORDS
        if category in matched
    )


def _control_flow_density(lines: list[str], language: str, text: str = "") -> float:
    """制御フローを含む行の割合。

    **分母は元テキストの非空行**のまま (コメント行も 1 行として数える)。
    **分子だけ**をコメント・文字列リテラルを潰したテキストで数える。分母から
    コメントを除くと全ファイルの密度が一斉に動くうえ、「1 行あたりどれだけ
    分岐が詰まっているか」という指標の意味が変わるため、誤検出の除去
    (分子側) に限定している。

    ``text`` を渡さない呼び出しでは行単位のマスクにフォールバックする
    (複数行文字列・ブロックコメントは潰せない)。
    """
    non_empty = [line for line in lines if line.strip()]
    if not non_empty:
        return 0.0

    masked_lines = lines
    if text:
        candidate = mask_comments_and_strings(text, language).splitlines()
        # マスクは長さと改行位置を保つので通常は行数が一致する。万一ずれたら
        # (改ページ文字が文字列内にある等) マスクせず元の行で数える。
        if len(candidate) == len(lines):
            masked_lines = candidate
    else:
        masked_lines = [
            mask_comments_and_strings(line, language) for line in lines
        ]

    pattern = _control_flow_re(language)
    hits = sum(
        1
        for original, masked in zip(lines, masked_lines)
        if original.strip() and pattern.search(masked)
    )
    return hits / len(non_empty)


def compute(loaded, language: str, path: Path) -> Metrics:
    lines = loaded.lines
    line_count = len(lines)
    if line_count == 0:
        return Metrics(
            line_count=0,
            def_count=0,
            import_category_count=0,
            import_categories=(),
            control_flow_density=0.0,
            vague_filename=is_vague_filename(path),
        )

    top_level: tuple[TopLevelDef, ...] | None = None
    if language == "python":
        exact = count_defs_python(loaded.text)
        def_count = exact if exact is not None else _count_defs_generic(lines)
        top_level = top_level_defs_python(loaded.text)
    else:
        def_count = _count_defs_generic(lines)
    if top_level is None:
        top_level = _top_level_defs_generic(lines)

    collected_imports = _collect_import_categories(lines, language)

    return Metrics(
        line_count=line_count,
        def_count=def_count,
        import_category_count=len(collected_imports),
        import_categories=tuple(category for category, _ in collected_imports),
        control_flow_density=_control_flow_density(lines, language, loaded.text),
        vague_filename=is_vague_filename(path),
        top_level_defs=top_level,
        import_modules=collected_imports,
    )
