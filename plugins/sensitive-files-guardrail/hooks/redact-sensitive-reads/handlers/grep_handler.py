"""Grep tool 用 handler (0.34.0、最小対応)。

## なぜ Grep を対象に入れるか

``output_mode: "content"`` の Grep は**一致行をそのまま返す**ので、機密
ファイルを指した Grep は値の一部をコンテキストに載せる。0.33.x までの
「Grep / Glob は対象外」という整理は、シェルの動的展開と書き込み防止
(sandbox) を理由にしていたが、どちらも Grep には当てはまらない
(Grep は shell を介さず、名前付きの path / glob を受け取るだけ)。

ただし **macOS / Linux の既定では Grep ツールは tool set に載らない**
(公式 tools reference 逐語: Claude は Bash の ``find`` / ``grep`` を使う)。
Grep が実際に呼ばれるのは Windows 既定 / ``--tools`` ``--allowedTools`` で
明示指名した場合 / Bash が deny されている場合 / subagent の tools に Grep が
あって Bash が無い場合。つまりこの handler は「第一級の読み取り経路を塞ぐ」
ものではなく、**Bash 経由の ``grep`` と判定を揃えるための対称性**の対応。

## 判定 (Bash handler と同じ基準)

- ``tool_input.path`` が**ファイル**を指し機密パターンに一致 → **deny**
- ``tool_input.glob`` が機密名 (literal) / dotenv stem に展開されうる glob
  (``_glob_operand_is_dotenv_match``) に一致 → **deny**
- ``tool_input.glob`` がそれ以外の**ワイルドカードを含む** glob
  (``*.pem`` / ``id_rsa*`` / ``*.env`` / ``*.py``) → **``ask_or_allow``**
  (default=ask / autonomous=allow)。Bash の ``glob_uncertain`` と同じ三態
- それ以外 (``path`` 未指定 / ディレクトリ / 非機密 literal) → **allow**
- ``glob`` は Claude Code と同じく空白・波括弧の外のカンマで片に分け、片ごとに
  上の 3 つを当てて最も強いものを採る (0.36.9。``"*.txt,.env"`` は ``.env`` と
  同じ deny)
- 片は ripgrep と同じくバックスラッシュのエスケープを解いた形でも判定する (0.36.10。
  POSIX のみ。``"\\.npmrc"`` は ``.npmrc`` と、``"*\\.env"`` は ``*.env`` と同じ deny)
- ``!`` で始まる片は ripgrep の除外で検索対象を足さないので判定しない。文字列全体の
  読みの deny も、片が全部除外のときと除外の片だけで当たるときは、除外の片を除いた
  文字列で読み直す (0.36.12。``"!.env"`` / ``"a.txt,!.env"`` は allow。除外でない片
  との連結でだけ当たる ``"credentials,!x.json"`` は 0.36.11 と同じ deny)
- 内部例外は ``__main__`` の catch-all が ``ask_or_deny`` に倒す

**``ask`` を作らないのはディレクトリ走査だけ** (0.34.0 のマージ前レビュー
P2-3、ユーザー判定): ``path`` がディレクトリ / 未指定のときは、その配下の
機密ファイルの行が結果に混ざりうるが **allow** にする。Bash の
``grep -r X .`` と同じ既知の限界として扱う (ここで deny / ask すると
``python -m venv .env`` のように機密名のディレクトリがある構成で全検索が
止まる)。``output_mode`` は判定に使わない — ``files_with_matches`` でも
ファイル名は漏れるが、それは「basename は漏れる」という既存の非目的の範囲。

### glob の三態を Bash に揃えた理由と、揃え方の限界

0.34.0 の初版は「``ask`` は作らない」方針で wildcard glob を全部 allow に
していたが、それだと **Bash より緩い**: 同じ意図の ``grep X *.pem`` は Bash
handler で ``ask_or_allow`` になる。しかも Grep が実際に呼ばれる条件の 1 つは
「Bash が deny されている」なので、**Bash の ask が効かない状況でだけ Grep が
使われ、そこで Grep はより緩い**という順序になっていた。

揃え先は Bash の **positional operand** (``grep X *.py`` = ask)。Grep の
``glob`` は「検索対象を絞る filter」なので Bash での真の同型は
``grep -rn X --include='*.py' .`` (実測 allow) とも読めるが、判定境界は
positional 側 (= 過剰 ask 側) に倒した。``_glob_operand_is_dotenv_match`` /
``_has_glob`` をそのまま再利用するので、判定表は MATRIX の Bash glob 行と
1:1 で並ぶ。

### ブレース展開 (0.34.0 のマージ前レビュー P2-2)

Claude Code の ``glob`` は ``"*.{ts,tsx}"`` のようなブレース alternation を
解釈する。Bash 側には**同等の扱いが無い** (``{`` は hard-stop metachar として
``ask_or_allow`` に倒れるだけで、展開はしない) ため、Grep 側にだけ
「``{a,b}`` を展開して**各分岐で**判定する」を足す。結論は分岐の中で最も強い
ものを採る (deny > ask > allow) ので、**deny 方向にしか動かない**。
展開できない形 (閉じていない / 分岐数・ネストが上限超) は wildcard 扱いのまま
``ask_or_allow`` に落とす。

## tool_input の実形 (CLI 2.1.278 実測)

``{"pattern": ..., "path": ..., "glob": ..., "output_mode": ..., "-i": ...,
"-n": ..., "type": ..., "head_limit": ...}``。``path`` は **cwd 相対でも
絶対でも来る**し、ファイルでもディレクトリでも来る。``path`` / ``glob`` /
``output_mode`` は省略時 **key ごと存在しない**。この handler が見るのは
``path`` と ``glob`` だけで、他のキーは無視する。

``path`` は**モデルが書いたまま**届く (CLI 2.1.334 実測、0.36.8)。Read /
Edit / Write の ``file_path`` は Claude Code が ``~`` の展開と前後の空白の
除去を済ませた絶対パスで hook に届くが、Grep の ``path`` にはその処理が無く、
実行時に同じ展開をしてから検索する (``~/x/keep.pem`` も ``" /abs/keep.pem"``
もホーム・絶対パスの ``keep.pem`` を検索した)。hook も
``core.safepath.expand_like_cli`` で同じ展開をしてから判定する。Windows では
Git Bash の表記 ``/c/...`` を ``C:\\...`` に読み替えてから検索するので、hook も
同じく読み替える (0.36.11。CLI 2.1.334 の本体の読み。Windows の実機では未実測)。

``glob`` も**書いたまま**届き、Claude Code は実行時に空白とカンマで分けて、
片ごとに ``--glob`` で ripgrep に渡す (CLI 2.1.334 の本体の読みと実測、
0.36.9)。``"*.txt,.env"`` / ``"*.py .env"`` / ``".env "`` は ``--glob .env``
を含む。hook は ``_split_like_cli`` で同じ分け方をしてから片ごとに判定する
(``_glob_verdict``)。明示した ``--glob`` は ``.gitignore`` を上書きするので、
gitignore 済みの ``.env`` は、リポジトリの root の走査では返らないが、この形では
返る (nested の claude で実測)。
"""
from __future__ import annotations

import os
import re
from pathlib import PurePath

from core import logging as L
from core import messages as M
from core import output
from _shared.matcher import is_sensitive, root_relative
from _shared.patterns import resolve_path_rule_root, resolve_project_root
from core.patterns import load_patterns
from core.safepath import _JS_TRIM_CHARS, classify, expand_like_cli, normalize


# Claude Code の Grep が glob を分ける空白。JavaScript の ``/\s+/`` の集合で、
# ``String.prototype.trim`` が落とす 25 文字と同じ (Bun 1.3.13 / Node 24 で全
# code point を総当たりして一致を確かめた)。Python の ``\s`` は集合が違う
# (U+FEFF を含まず、U+001C〜U+001F / U+0085 を含む) ので使わない
_CLI_GLOB_SPACE_RE = re.compile("[" + re.escape(_JS_TRIM_CHARS) + "]+")
# 片と片の間に来うる文字 (空白とカンマ)。除外の片を除いた文字列の前後を落とすのに使う
_CLI_GLOB_SEPARATORS = _JS_TRIM_CHARS + ","

# 波括弧を含む片をカンマで分けるときの走査 (CLI 2.1.334 の Grep 本体の正規表現を
# そのまま写した)。1 つの一致を 1 単位として読み、``{`` / ``}`` / ``,`` の単独の
# 一致だけを数える。エスケープ (POSIX はバックスラッシュとその次の 1 文字、Windows は
# ``\,`` だけ) と ``[...]`` の文字クラスは、中のカンマを区切りに数えないために
# 1 単位として飛ばす。``.`` が改行に一致しない差は、先に空白で分けるので効かない
_CLI_BRACE_SCAN_POSIX = re.compile(r"\\.|\[[!^]?\]?[^\]]*\]|[{},]")
_CLI_BRACE_SCAN_WINDOWS = re.compile(r"\\,|\[[!^]?\]?[^\]]*\]|[{},]")

# ripgrep のエスケープを解くときの走査 (0.36.10)。1 つの一致を 1 単位として読む:
# バックスラッシュとその次の 1 文字、``[...]`` の文字クラス (ripgrep はクラスの中の
# ``\`` をエスケープと読まない。rg 16.0.0 実測: ``[\!a]env`` は ``\`` / ``!`` / ``a`` の
# どれか + ``env``)
_RG_ESCAPE_SCAN = re.compile(r"\\.|\[[!^]?\]?[^\]]*\]")
# エスケープを解かずに残す文字。解くと literal だった文字がワイルドカード・波括弧・
# 文字クラスとして読まれ、ripgrep より広く読む (``\*.env`` は ``*.env`` という名前の
# ファイルだけを検索する)。これらの前のバックスラッシュは 0.36.9 までと同じ読み
_RG_ESCAPE_KEEP = frozenset("*?[]{},\\")


# ブレース展開の上限。``{a,b}{c,d}…`` は直積なので、上限を置かないと 2 秒の
# hook 予算を展開だけで使い切りうる。上限を超えた形は「判定できない wildcard」
# として ``ask_or_allow`` に落ちる (= 展開の失敗は緩い側ではなく ask 側)。
_MAX_BRACE_GROUPS = 8
_MAX_BRACE_BRANCHES = 64

# Grep の ``glob`` でワイルドカードと見なす文字。Bash の ``_GLOB_CHARS``
# (``*?[``) に ``{`` を足したもの — Claude Code の Grep は ``"*.{ts,tsx}"`` の
# ブレース alternation を解釈するため (Bash は ``{`` を hard-stop として扱う
# ので ``_GLOB_CHARS`` には入っていない)。
_BRACE_CHAR = "{"


def _split_top_level(body: str) -> list[str]:
    """ブレース本体を**最上位の**カンマで分ける (ネストした ``{}`` は保つ)。"""
    parts: list[str] = []
    depth = 0
    cur: list[str] = []
    for ch in body:
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
        elif ch == "," and depth == 0:
            parts.append("".join(cur))
            cur = []
            continue
        cur.append(ch)
    parts.append("".join(cur))
    return parts


def _expand_braces(glob: str) -> list[str] | None:
    """``{a,b}`` を直積展開した文字列のリスト。展開できなければ ``None``。

    ``None`` になるのは「``{`` の数が上限超」「閉じていない」「分岐数が上限超」。
    呼出側はこれを **allow ではなく ``ask_or_allow``** として扱う。
    """
    if _BRACE_CHAR not in glob:
        return [glob]
    if glob.count(_BRACE_CHAR) > _MAX_BRACE_GROUPS:
        return None
    i = glob.index(_BRACE_CHAR)
    depth = 0
    close = -1
    for j in range(i, len(glob)):
        if glob[j] == "{":
            depth += 1
        elif glob[j] == "}":
            depth -= 1
            if depth == 0:
                close = j
                break
    if close < 0:
        return None  # 閉じていないブレース
    prefix, body, suffix = glob[:i], glob[i + 1 : close], glob[close + 1 :]
    out: list[str] = []
    for alt in _split_top_level(body):
        sub = _expand_braces(prefix + alt + suffix)
        if sub is None:
            return None
        out.extend(sub)
        if len(out) > _MAX_BRACE_BRANCHES:
            return None
    return out


def _split_like_cli(glob: str, *, windows: bool = os.name == "nt") -> list[str]:
    """Claude Code の Grep が ``glob`` を ``--glob`` の片に分ける処理を写す (0.36.9)。

    CLI 2.1.334 の Grep 本体の読み (nested の claude の実測と合う):

    1. 空白 (JavaScript の ``/\\s+/``) で分ける
    2. ``{`` と ``}`` を両方含む片は、波括弧の外のカンマで分ける (エスケープと
       ``[...]`` の中のカンマは数えない。``}`` が多くても深さは 0 より下がらない)
    3. それ以外の片はカンマで分ける
    4. 空の片を落とす

    ``windows`` は CLI がプラットフォームで切り替えるエスケープの読み (Windows は
    ``\\`` がパスの区切りなので ``\\,`` だけを 1 組と読む)。CLI はこの後、片の
    先頭の ``./`` を検索先からの位置に書き換えるが、basename は変わらないので写さない。
    """
    scan = _CLI_BRACE_SCAN_WINDOWS if windows else _CLI_BRACE_SCAN_POSIX
    pieces: list[str] = []
    for word in _CLI_GLOB_SPACE_RE.split(glob):
        if "{" in word and "}" in word:
            depth = 0
            start = 0
            for m in scan.finditer(word):
                token = m.group()
                if token == "{":
                    depth += 1
                elif token == "}":
                    depth = max(0, depth - 1)
                elif token == "," and depth == 0:
                    pieces.append(word[start : m.start()])
                    start = m.end()
            pieces.append(word[start:])
        else:
            pieces.extend(word.split(","))
    return [p for p in pieces if p]


def _unescape_like_rg(piece: str, *, windows: bool = os.name == "nt") -> str:
    """ripgrep が片を読むときのバックスラッシュのエスケープを解いた形 (0.36.10)。

    ripgrep (globset) は POSIX で ``\\x`` を「x そのもの」と読む (rg 16.0.0 実測:
    ``--glob '\\.npmrc'`` / ``'.np\\mrc'`` は ``.npmrc`` を、``'*\\.env'`` は ``*.env``
    と同じファイルを検索する)。``fnmatch`` と ``is_sensitive`` はバックスラッシュを
    literal の文字として読むので、解かずに判定すると ``\\.npmrc`` は機密名に当たらない。

    - 解くのは ``_RG_ESCAPE_KEEP`` に無い文字の前のバックスラッシュだけ。ワイルドカード・
      波括弧・文字クラスの記号の前は残す (解くと ripgrep より広く読む)
    - ``[...]`` の文字クラスの中は触らない (ripgrep もクラスの中ではエスケープと読まない)
    - Windows は解かない (バックスラッシュはパスの区切り。Windows の ripgrep の読みは
      未確認なので、0.36.9 と同じ読みのまま)
    """
    if windows or "\\" not in piece:
        return piece
    out: list[str] = []
    pos = 0
    for m in _RG_ESCAPE_SCAN.finditer(piece):
        unit = m.group()
        out.append(piece[pos : m.start()])
        if unit[0] == "\\" and unit[1] not in _RG_ESCAPE_KEEP:
            unit = unit[1]
        out.append(unit)
        pos = m.end()
    out.append(piece[pos:])
    return "".join(out)


def _exclusion_parts(glob: str, pieces: list[str]) -> tuple[str, str] | None:
    """``glob`` を、除外の片 (``!`` で始まる片) を除いた文字列と、除外の片だけを
    残した文字列に分ける (0.36.12)。

    ``pieces`` は ``glob`` を ``_split_like_cli`` で分けた片 (``_glob_verdict`` の
    片の判定と同じ分け方)。除外の片が無ければ ``None``。どちらの文字列も、片を
    その直前の区切り (空白とカンマ) と一緒に振り分け、最後に前後の区切りを落とす
    (``"a.txt,!.env"`` → ``("a.txt", "!.env")``、``"!.env,credentials,a.json"`` →
    ``("credentials,a.json", "!.env")``、``"!.env"`` → ``("", "!.env")``)。片の間の
    区切りは書いたまま残す (片をまたいで当たる利用者の rule の読みを変えないため)。

    位置は前から順に探す。片と片の間は区切り (空白とカンマ) だけで、片は区切りの
    文字で始まらないので、前の片の終わりから探した最初の一致が、その片の位置になる。
    """
    if not any(p.startswith("!") for p in pieces):
        return None
    rest: list[str] = []
    excluded: list[str] = []
    pos = 0
    for piece in pieces:
        start = glob.index(piece, pos)
        (excluded if piece.startswith("!") else rest).append(
            glob[pos : start + len(piece)]
        )
        pos = start + len(piece)
    return (
        "".join(rest).strip(_CLI_GLOB_SEPARATORS),
        "".join(excluded).strip(_CLI_GLOB_SEPARATORS),
    )


def _glob_verdict(
    glob: str, rules: list[tuple[str, bool]]
) -> tuple[str, str]:
    """``tool_input.glob`` の判定と、deny の文面に出す glob を返す (0.36.9)。

    Claude Code が ripgrep に渡す片 (``_split_like_cli``) ごとに
    ``_one_glob_verdict`` を当て、最も強い結論 (deny > pause > allow) を採る。
    deny の文面には当たった片を出す (``"*.txt,.env"`` は ``.env`` 単独と同じ
    文面と除外の案内になる)。

    0.36.8 までの読み (文字列全体を 1 つの glob として判定) の deny と pause も
    和に入れる。分けた片がどれも当たらないのに全体では当たる形
    (``"credentials,a.json"`` が ``credentials*.json`` に当たる) は、CLI の片では
    検索されないが、旧版の deny を外さないために deny のまま残す。

    ``!`` で始まる片は ripgrep の除外 (``--glob '!x'``) で検索対象を足さないので、
    片としては判定しない (``"*.py,!.env"`` は 0.36.8 と同じ ask)。全体の読みの
    deny も、除外の片だけで当たったものは外す (0.36.12)。全体の読みが deny で、
    片が全部除外のとき、または除外の片だけで当たるとき (除外の片のどれかが単独で
    当たり、除外の片だけを残した文字列でも全体の読みが当たる) は、除外の片を除いた
    文字列 (``_exclusion_parts``) で全体の読みをやり直し、その結論を採る:

    - ``"!.env"`` / ``"a.txt,!.env"`` は除外の片を除くと ``""`` / ``"a.txt"`` で
      当たらないので allow
    - ``"!x.secret,credentials,a.json"`` は ``"credentials,a.json"`` が当たるので
      deny のまま (文面は除いた後の形を名指す。``!`` で始まらないので、除外の案内が
      ``!!`` を勧めない)
    - 除外の片を単独で読んでも当たらず、除外でない片との連結でだけ当たる形
      (``"credentials,!x.json"`` が ``credentials*.json`` に、``".env.example,!node_modules"``
      が ``.env.*`` に当たる) と、機密名の除外の片があっても除外の片だけの文字列では
      当たらない形 (``"credentials,!x.pem,!x.json"``) は読み直さない。判定も文面も
      0.36.11 と同じ deny

    全体の読みが pause のとき・除外の片が無いときも 0.36.11 と同じ読み。

    片は ripgrep がエスケープを解いた形 (``_unescape_like_rg``) でも判定する
    (0.36.10。``\\.npmrc`` は ``.npmrc`` と同じ deny)。解く前の形の判定 (0.36.9) も
    和に入れるので、0.36.9 の deny と ask は外れない。deny の文面には、先に当たった
    解いた形を出す (``\\.npmrc`` は ``.npmrc`` 単独と同じ文面。``\\.env`` のように解く前の
    形でも当たる片は、解いた形の除外を足しても、解く前の形を名指す deny が続く)。
    """
    verdict = "allow"
    # 下の読み直しも同じ片を使う (分け方を片の判定と揃える)
    pieces = _split_like_cli(glob)
    for piece in pieces:
        if piece.startswith("!"):
            # ripgrep の除外 (``--glob '!x'``)。検索対象を足さないので片としては
            # 判定しない (0.36.8 までの読みは下の全体の判定が残す)
            continue
        # 解いた形を先に見る。同じ形になった片は 1 回だけ判定する
        for reading in dict.fromkeys((_unescape_like_rg(piece), piece)):
            v = _one_glob_verdict(reading, rules)
            if v == "deny":
                return "deny", reading
            if v == "pause":
                verdict = "pause"
    whole = _one_glob_verdict(glob, rules)
    whole_target = glob
    if whole == "deny":
        # 除外の片だけで当たった deny は外す (0.36.12)。片が全部除外のとき、または
        # 除外の片だけで当たるときだけ、除外の片を除いた文字列で全体の読みをやり直す
        # (空なら名前として判定しない)。除外でない片との連結でだけ当たる形は 0.36.11 と同じ
        parts = _exclusion_parts(glob, pieces)
        if parts is not None:
            rest, excluded = parts
            if not rest or (
                any(
                    _one_glob_verdict(p, rules) == "deny"
                    for p in pieces
                    if p.startswith("!")
                )
                and _one_glob_verdict(excluded, rules) == "deny"
            ):
                whole = _one_glob_verdict(rest, rules) if rest else "allow"
                whole_target = rest
    if whole == "deny":
        return "deny", whole_target
    if whole == "pause":
        verdict = "pause"
    return verdict, glob


def _one_glob_verdict(glob: str, rules: list[tuple[str, bool]]) -> str:
    """1 つの glob の判定を ``"deny"`` / ``"pause"`` / ``"allow"`` で返す。

    分岐ごとに Bash operand と**同じ規則**を当て、最も強い結論を採る:

    - ``_glob_operand_is_dotenv_match``: dotenv stem (``.env`` / ``.envrc``)
      に shell の pathname expansion で展開されうる → ``deny``
    - ワイルドカードを含むそれ以外 (``*.pem`` / ``id_rsa*`` / ``*.env`` /
      ``*.py``) → ``pause`` (Bash の ``glob_uncertain`` と同じ三態)
    - ワイルドカードを含まない literal → basename として ``is_sensitive``
      (一致すれば ``deny``、しなければ ``allow``)

    ``{`` を含む glob は、展開結果が全部 literal 非機密でも ``pause`` 止まり
    (``{`` 自体をワイルドカードと見なす)。展開は ``deny`` 方向にしか動かさない。

    ``dotglob=True`` で判定する: Grep の ``glob`` は shell ではなく ripgrep
    (gitignore 流) が解釈し、先頭ドットは特別扱いされない。``*`` / ``*.env`` /
    ``[.]env`` / ``?env`` は ``.env`` に一致するので deny。``*.py`` のように
    dotenv stem に一致しえない wildcard だけが ``pause``。
    """
    # 循環 import を避けるため関数内 import (operand_lexer は bash handler の
    # サブモジュールだが、glob の意味論はツール非依存なのでそのまま使える)
    from handlers.bash.operand_lexer import (
        _glob_operand_is_dotenv_match,
        _has_glob,
    )

    branches = _expand_braces(glob)
    if branches is None:
        # 展開できない形は「判定できない wildcard」として ask に落とす
        return "pause"

    # ``{`` 自体をワイルドカードと見なす: 展開結果が全部 literal 非機密でも
    # ``ask`` 止まりにする (Bash は ``cat {a,b}`` を hard-stop で ask にする
    # ので結論が揃う)。展開は **deny 方向にしか動かさない**。
    verdict = "pause" if _BRACE_CHAR in glob else "allow"
    for branch in branches:
        if _has_glob(branch):
            # wildcard を含む分岐だけ dotenv stem の展開判定を先に当てる。
            # literal 分岐にまで当てると、利用者の ``!.env`` (last-match-wins の
            # 除外) を見ずに deny してしまう (マージ前レビューの指摘)
            # Grep の glob は shell の pathname expansion ではなく ripgrep /
            # gitignore 流で、**先頭ドットは特別扱いされない** (``rg -g '*'`` や
            # ``-g '[.]env'`` は ``.env`` を検索する。マージ前レビューの指摘)。
            # Bash の既定 (dotglob 無効) で判定すると ``*`` / ``*.env`` /
            # ``[.]env`` / ``?env`` が pause に落ち、autonomous では allow で
            # dotenv の中身が返る。``dotglob=True`` で fnmatch の意味論に戻す
            # ただし basename 側が ``*`` / ``**`` だけの glob (``*`` / ``src/**``)
            # は「絞り込み」ではなく走査そのもので、``path`` にディレクトリを
            # 渡したときと同じ露出 (既知の限界としてディレクトリ走査は allow
            # 側)。dotenv 判定に掛けると全 mode で deny になり、絞り込みの無い
            # 走査より厳しくなって整合しないので、他の不確定 wildcard と同じ
            # ``pause`` に留める
            if branch.rsplit("/", 1)[-1] in ("*", "**"):
                verdict = "pause"
                continue
            if _glob_operand_is_dotenv_match(branch, dotglob=True):
                return "deny"
            verdict = "pause"
            continue
        # literal glob は path とは限らない文字列なので basename だけで判定
        # する (Bash operand と同じ ``parts=False`` 相当。path 形 rule も
        # 基準を確定できないので評価しない)。rules を通すので除外 (``!.env``)
        # も Read / Bash の literal operand と同じく効く
        if is_sensitive(PurePath(branch), rules, parts=False, root=None):
            return "deny"
    return verdict


def handle(envelope: dict) -> dict:
    """Grep tool の PreToolUse envelope を受け取り、hook 出力 dict を返す。

    envelope 例:
        {"tool_input": {"pattern": "KEY", "path": ".env"}, "cwd": "...",
         "permission_mode": "default"}
    """
    tool_input = envelope.get("tool_input") or {}
    raw_path = tool_input.get("path")
    raw_glob = tool_input.get("glob")
    cwd = envelope.get("cwd", "")

    has_path = isinstance(raw_path, str) and raw_path
    has_glob = isinstance(raw_glob, str) and raw_glob
    if not has_path and not has_glob:
        return output.make_allow()

    try:
        rules = load_patterns(cwd=cwd)
    except (FileNotFoundError, OSError) as e:
        L.log_error("patterns_unavailable", type(e).__name__)
        return output.ask_or_deny(M.policy_unavailable("pause", "Grep"), envelope)

    if not rules:
        return output.make_allow()

    if has_path:
        # Claude Code は Grep の path を展開しないまま hook に渡し、実行時に
        # ``~`` / ``~/`` の展開と前後の空白の除去をしてから検索する (CLI 2.1.334
        # 実測。モジュール docstring の「tool_input の実形」)。同じ展開を通して
        # から判定し、deny の文面にも展開後の形を出す (空白付きのまま出すと、
        # 除外の案内の basename に空白が残る)
        try:
            expanded = expand_like_cli(raw_path)
            path = normalize(expanded, cwd)
        except (ValueError, OSError) as e:
            L.log_error("normalize_failed", type(e).__name__)
            return output.ask_or_deny(M.read_ask("normalize_failed"), envelope)

        # path 形 rule の基準 root。別 checkout (main ↔ worktree) のファイルは
        # その checkout 基準に読み替える (0.35.0)。判定と下の除外案内 (relpath)
        # の両方がこの root を使う
        root = resolve_path_rule_root(str(path), resolve_project_root(cwd))
        if is_sensitive(path, rules, root=root):
            cls = classify(path)
            uncertain: str | None = None
            L.log_info("grep_classify", cls)
            if cls == "symlink":
                # Read handler と同じ扱い (リンク先が意図した参照か判らない)。
                # ただし即 return せず ``glob`` の確定判定を先に見る — path が
                # 不確定でも glob 単独で deny が確定するなら deny が勝つ
                # (OR = 最も強い判定。マージ前レビューの指摘)
                uncertain = M.read_ask("symlink")
            elif cls == "special":
                uncertain = M.read_ask("special")
            elif cls == "error":
                uncertain = M.read_ask("io_error")
            if uncertain is not None:
                if has_glob:
                    verdict, target = _glob_verdict(raw_glob, rules)
                    if verdict == "deny":
                        L.log_info("grep_classify", "glob_match")
                        return output.make_deny(M.grep_deny("glob", target))
                return output.ask_or_deny(uncertain, envelope)
            if cls == "regular":
                L.log_info("grep_classify", "path_match")
                return output.make_deny(
                    M.grep_deny(
                        "path", expanded, relpath=root_relative(path, root) or ""
                    )
                )
            # directory / missing: ファイルの内容を直接返す指定ではないので
            # allow (モジュール docstring の「ディレクトリ走査」節)。

    if has_glob:
        verdict, target = _glob_verdict(raw_glob, rules)
        if verdict == "deny":
            L.log_info("grep_classify", "glob_match")
            return output.make_deny(M.grep_deny("glob", target))
        if verdict == "pause":
            L.log_info("grep_classify", "glob_uncertain")
            # lenient allow の開示 note は Bash と**同じ絞り**を通す
            # (``core/output.py`` の「載せる対象は全件ではない」契約)。
            # glob だけを渡すので、``*.pem`` には載り ``*.py`` には載らない。
            # 絞りは空白でしか分けないので、全体で載らなかったときだけ、CLI が
            # 分けた片を並べて絞り直す (``*.pem,*.py`` にも ``*.pem`` と同じく
            # 載る。0.36.9)
            from handlers.bash_handler import _gate_lenient_note

            paused = output.ask_or_allow(M.grep_pause(raw_glob), envelope)
            gated = _gate_lenient_note(paused, raw_glob, rules)
            if output.additional_context_of(gated):
                return gated
            return _gate_lenient_note(
                paused, " ".join(_split_like_cli(raw_glob)), rules
            )

    return output.make_allow()
