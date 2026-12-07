#!/usr/bin/env python3
"""skill の `allowed-tools` に、Bash のワイルドカード付与が入っていないか検証する。

## なぜ検査するのか

`allowed-tools` は「確認なしで使える」付与で、制限ではない。
`Bash(python3 ".../builder.py" *)` のように `*` を含めると、読み取り専用のつもりの
付与が書き込み系の option (`--commit` など) まで確認なしで通す。argparse は省略形
(`--com` → `--commit`) も受け付けるので、`*` で特定の option だけを除く書き方も
抜ける。`Bash` 単独 (括弧なし) は、すべての Bash コマンドを確認なしにする。

## 規則

`plugins/*/skills/*/SKILL.md` の frontmatter にある `allowed-tools` のうち、Bash の
付与は**完全一致の形だけ**を許す。次を FAIL にする:

- `Bash(... *)` のように、括弧の中に `*` を含む形 (`Bash(git:*)` の旧記法も同じ)
- `Bash` 単独 (括弧なし)

例外が要る skill は ALLOWLIST に (SKILL.md の相対パスか `/` 終わりのディレクトリ,
付与の文字列) を足す。許可リストは「その範囲のその付与」だけに効く。他の skill や、
同じ skill の別のワイルドカード付与は通さない。

## 読めない形は FAIL にする (fail closed)

frontmatter は YAML の部分集合として自前で読む (CI に YAML ライブラリを足さない
ため)。読み方が YAML とずれると、違反が黙って通る。そこで、次の形は違反とは別に
FAIL にする:

- 検査が読めない形の frontmatter。検査が読めるのは、空行・`#` のコメント・字下げなしの
  `key: value` の行 (key は語 (`\\w` と `-`) か、それを引用符で囲んだもの)・最初の key の
  後ろの字下げした行・字下げなしの `- ` の行・閉じ括弧 (`]`・`}`) だけの行 (直前の key の値の
  続き) だけでできた frontmatter。
  それ以外の行があれば、`allowed-tools` の有無に関係なく FAIL にする。Claude Code は YAML として
  読むので、全部の key を字下げした形 (タブも)・flow mapping `{...}`・エスケープした key
  (`"allowed\\x2dtools"`)・merge key `<<` の `allowed-tools` も読む (CLI 2.1.337 の
  `claude plugin validate` で実測)
- 改行 (LF) でない行区切り (VT・FF・U+001C〜U+001E・U+0085・U+2028・U+2029) を含む frontmatter。
  Python の splitlines() はそこで行を分けるが YAML は分けないので、コメントの中に「最初の key」を
  隠すと、字下げした allowed-tools を Claude Code はトップレベルの key と読む (CLI 2.1.335〜2.1.337
  の validate で実測)。値の中の U+2028 / U+2029 / U+0085 も行の区切りとして読む (YAML では正当な
  値でも FAIL になる)
- 付与の形 (`Tool` か `Tool(...)`) に合わない項目 (読み違えの兆候)
- 括弧の中に ` #` を含む項目 (YAML ではそこからコメントになる)
- `allowed-tools` のキーが 2 回以上ある (YAML では後勝ちで、どちらを読むかで結果が変わる)
- トップレベルにあるのにキーとして読めない `allowed-tools` の行 (語の前に文字・数字・`_`・`-` が付いた
  `disallowed-tools` などは別のフィールドで、この検査の対象外。値も検査しない)
- 閉じていない flow list
- キーの値の生テキストに `Bash` があるのに、Bash の付与を 1 つも読み取れなかった

## frontmatter の切り出し (Claude Code と揃える)

Claude Code の読み方に合わせる (CLI 2.1.337 の `claude plugin validate` で実測)。先頭の `---` から**最初に
現れる `---`** までが frontmatter で、その `---` は単独の行でなくてよい。

- 開きの `---` の後ろに `---` が 1 つも無いもの (`...` で終えて本文にも `---` が無い形・
  閉じ無し) は FAIL にする。Claude Code は frontmatter として読まないので、name も
  description も allowed-tools も効かない (壊れた skill を黙って通さない)
- `...` で終えていても、本文のどこかに `---` (水平線や表の区切り) があれば、Claude Code は
  そこまでを frontmatter として読む (`...` は閉じにならない)。検査も同じ範囲を読む
- 閉じの `---` が単独の行でない形 (`---x`・`----`・`--- x`・値の途中の `---` など) は、
  Claude Code が閉じと読んだ位置でずれるので FAIL にする。字下げだけの `  ---` は単独の行として扱う
- 先頭が開きの形でないもの (` ---` のように行頭に空白がある・`---` で始まらない・
  `---x`・`----`) は、Claude Code も frontmatter なしと読むので skip する

## 使い方

    python3 scripts/check_skill_allowed_tools.py [--root <repo root>]

exit 0 = 違反なし、exit 1 = 違反あり (または検査対象の skill が 0 件)。
"""
from __future__ import annotations

import argparse
import pathlib
import re
import sys

# 例外 (許可の範囲, 付与の文字列)。範囲が `/` で終わるものは、そのディレクトリ配下の
# SKILL.md すべてに効く (skill の追加・削除で書き換えが要らない)。それ以外は
# その SKILL.md の 1 件だけに効く。root からの相対パスで書く。
# 現状はすべて「Bash 単独」で、この検査の導入前から付いていたもの。
# - llms-docs の skill は、引数が質問ごとに変わるスクリプトを打つので完全一致に絞れない
#   (各 SKILL.md に理由がある)。skill 単位でなく skills 配下で許可する
# - codex-pr-review の skill は、PR 番号やファイルパスが呼び出しごとに変わるので絞れない
#   (理由は SKILL.md の同梱スクリプトの節)。1 skill 単位で許可する
# 付与が 1 件も無い許可は、下の「実体の無い許可リスト」検査が FAIL にする。
ALLOWLIST: frozenset[tuple[str, str]] = frozenset(
    {
        ("plugins/llms-docs/skills/", "Bash"),
        ("plugins/codex-pr-review/skills/iterating-pr-codex-reviews/SKILL.md", "Bash"),
    }
)


def _allow_covers(scope: str, rel: str) -> bool:
    """許可の範囲が SKILL.md の相対パスに効くか (`/` 終わりは配下、他は完全一致)。"""
    if scope.endswith("/"):
        return rel.startswith(scope)
    return rel == scope


# コロンの前の `allowed-tools` の語 (語の境界つき。`disallowed-tools` は別のフィールドなので当てない)
_KEY_WORD_RE = re.compile(r"(?<![\w-])allowed-tools")
# `allowed-tools:` のキー行 (引用符付きのキー、コロンの前の空白も同じキーとして扱う)
_KEY_RE = re.compile(r"""^\ufeff?["']?allowed-tools["']?\s*:""")
# 付与 1 件の形。これに合わない項目は読み違えの兆候として FAIL にする
_ENTRY_RE = re.compile(r"[A-Za-z][A-Za-z0-9_.:-]*(\(.*\))?", re.DOTALL)
_BASH_WORD_RE = re.compile(r"\bBash\b")
# block list の項目 (`- X`。`-` の後は空白かタブ)
_ITEM_RE = re.compile(r"-(?:\s+|$)")

# 検査が読める形のトップレベルの key の行 (字下げなしの `key:` の後ろが空白か行末)。key は語
# (`\w` と `-`) か、それを引用符で囲んだもの。引用符の中にエスケープを書けないので、key の綴りが
# YAML の読む key と一致する。先頭の BOM は `_KEY_RE` と同じく認める
_WORD_KEY = r"\w[\w-]*"
_TOP_KEY_RE = re.compile(rf"""\ufeff?(?:{_WORD_KEY}|"{_WORD_KEY}"|'{_WORD_KEY}')[ \t]*:(?:[ \t]|$)""")
_SHAPE = "検査が読めない形の frontmatter"
# 複数行の flow list / mapping の閉じ括弧だけの行 (字下げなし。後ろは空白とコメントだけ)
_FLOW_CLOSE_RE = re.compile(r"[\]}]+(?:[ \t]+#.*)?")


def _shape_problem(frontmatter: list[str]) -> str | None:
    """検査が読めない形の frontmatter なら、その理由を返す (最初の 1 行だけ)。

    Claude Code (CLI 2.1.337 の `claude plugin validate` で実測) は frontmatter を YAML として読むので、
    全部の key を字下げした形 (タブも。タブを空白に置き換えて読み直す)・flow mapping `{...}`・
    エスケープした key (`"allowed\\x2dtools"`)・merge key `<<`・tag (`!!str`)・anchor (`&a`)・`?` の
    key の `allowed-tools` も読む。検査は行単位で読むので、これらを読めずに通してしまう。そこで、
    検査が読める行 (空行・コメント・字下げなしの key の行・最初の key の後ろの字下げした行・
    字下げなしの `- ` の行・閉じ括弧だけの行) 以外を含む frontmatter は、`allowed-tools` の有無に
    関係なく FAIL にする
    """
    seen_key = False
    for line in frontmatter:
        stripped = line.strip()
        if not stripped:
            continue
        if stripped.startswith("#"):
            continue
        if line[0].isspace():
            if not seen_key:
                return (
                    f"{_SHAPE} (最初の key の行が字下げされている `{stripped}`)。YAML では全部の key を"
                    "字下げしてもトップレベルの key になる。key は字下げせずに書く"
                )
            continue
        if _TOP_KEY_RE.match(line):
            seen_key = True
            continue
        if seen_key and (_ITEM_RE.match(line) or _FLOW_CLOSE_RE.fullmatch(line.rstrip())):
            continue
        return (
            f"{_SHAPE} (字下げなしの `key: value` の行ではない `{stripped}`)。検査が読める key は語 "
            "(英数字・`_`・`-`) か、それを引用符で囲んだもので、`:` の後ろは空白か行末。"
            "flow mapping・merge key `<<`・エスケープを含む key・tag・anchor・`?` の key なども YAML の"
            "トップレベルの key になりうるので読まない。`...` の行は消し、key は字下げなしの `key: value` の行で書く"
        )
    return None


# Claude Code が frontmatter を切り出す形 (CLI 2.1.337 の `claude plugin validate` で実測。
# validate も skill の読み込みも同じ正規表現 `^---\s*\n([\s\S]*?)---\s*\n?` を使う)。
# 先頭の BOM を 1 つだけ落とし、開きの `---` (後ろは空白のみ) + 改行から、**最初に現れる
# `---` まで**が frontmatter。その `---` は行頭・単独の行でなくてよい (`---x`・`----`・
# 行の途中の `---` でも閉じる)。`...` は閉じにならない (本文の水平線の `---` があればそこで閉じる)。
# 開きの後ろに `---` が 1 つも無いものは、Claude Code では「frontmatter なし」で YAML の項目が
# 1 つも効かない。先頭が `---x`・`----`・空行・空白から始まるものも開きと読まない
#
# 空白は JavaScript の `\s` に合わせる。ECMAScript の `\s` は WhiteSpace と LineTerminator:
#   WhiteSpace     = TAB U+0009, VT U+000B, FF U+000C, ZWNBSP U+FEFF, USP (Unicode の Zs:
#                    U+0020, U+00A0, U+1680, U+2000-U+200A, U+202F, U+205F, U+3000)
#   LineTerminator = LF U+000A, CR U+000D, LS U+2028, PS U+2029
# Python の `\s` とは U+FEFF (JS だけ) と U+001C-U+001F・U+0085 (Python だけ) が違う。
# 一覧は Unicode 16.0 の Zs と、JS の `/\s/` を全コードポイントに当てた結果の両方と一致した
_JS_WS = r"[\u0009-\u000d\u0020\u00a0\u1680\u2000-\u200a\u2028\u2029\u202f\u205f\u3000\ufeff]"
_OPEN_RE = re.compile(rf"---{_JS_WS}*\n")
_FRONTMATTER_RE = re.compile(rf"---{_JS_WS}*\n([\s\S]*?)---{_JS_WS}*\n?")
# 閉じの行が単独の `---` か。後ろの空白は開きと同じく JS の `\s` も認める (U+FEFF は Python の
# `\s` に無い)。Python の `\s` も残す (後ろの U+0085 なども Claude Code の読みは変えない)
_CLOSE_LINE_RE = re.compile(r"\s*---[\s\ufeff]*")
_UNCLOSED = (
    "frontmatter が閉じていない (開きの `---` の後ろに `---` が無い。`...` は閉じにならない)。"
    "Claude Code は frontmatter として読まないので、name も description も allowed-tools も効かない"
)
# Python の `str.splitlines()` は行を分けるのに、YAML (Claude Code) は行を分けない文字 (`\r` は
# Path.read_text で `\n` にそろう)。frontmatter にあると、検査の行頭と YAML の行頭がずれる
_PY_ONLY_BREAKS = frozenset("\x0b\x0c\x1c\x1d\x1e\x85\N{LINE SEPARATOR}\N{PARAGRAPH SEPARATOR}")


def _frontmatter_lines(text: str) -> tuple[list[str] | None, list[str]]:
    """Claude Code が読む frontmatter の行と、読み方のずれの理由を返す。

    先頭が開きの形でない (Claude Code も frontmatter なしと読む) ときは (None, [])。
    開きはあるのに後ろに `---` が無いときは (None, [理由])。Claude Code が閉じと読む `---` が
    単独の行でないときは、行単位の読みとずれるので理由を返す。
    """
    if text.startswith("\ufeff"):  # Claude Code が落とす BOM は 1 つだけ
        text = text[1:]
    if _OPEN_RE.match(text) is None:
        return None, []
    # 後ろに `---` が無ければ照合しない (Claude Code と同じ早期判定)。閉じの無い長い入力で、
    # 開きの空白の後戻りごとに本文の末尾まで探す二乗の照合を避ける
    m = _FRONTMATTER_RE.match(text) if text.find("---", 3) >= 0 else None
    if m is None:
        return None, [_UNCLOSED]
    problems: list[str] = []
    close_start = m.end(1)
    line_start = text.rfind("\n", 0, close_start) + 1
    line_end = text.find("\n", close_start)
    line_end = len(text) if line_end == -1 else line_end
    if not _CLOSE_LINE_RE.fullmatch(text[line_start:line_end]):
        problems.append(
            "frontmatter の閉じが `---` だけの行ではない (Claude Code は最初に現れる `---` "
            f"で閉じる): `{text[line_start:line_end].strip()}`"
        )
    body = m.group(1)
    breaks = sorted({f"U+{ord(c):04X}" for c in body if c in _PY_ONLY_BREAKS})
    if breaks:
        problems.append(
            f"{_SHAPE} (改行でない行区切り {', '.join(breaks)} を含む)。検査はそこで行を分けるが YAML は"
            "分けないので、コメントや値の中に key の行を隠せる。改行 (LF) 以外の行区切りを消す"
        )
    return body.splitlines(), problems


def _strip_comment(line: str) -> str:
    """括弧と引用符の外で、行頭か空白の直後にある `#` から行末までを捨てる。"""
    depth = 0
    quote = ""
    for i, ch in enumerate(line):
        if quote:
            if ch == quote:
                quote = ""
            continue
        if ch in "\"'":
            quote = ch
        elif ch == "(":
            depth += 1
        elif ch == ")":
            depth = max(0, depth - 1)
        elif ch == "#" and depth == 0 and (i == 0 or line[i - 1].isspace()):
            return line[:i].rstrip()
    return line


def _split_tokens(raw: str) -> list[str]:
    """空白かカンマで区切る。括弧と引用符の中では区切らない。"""
    tokens: list[str] = []
    buf: list[str] = []
    depth = 0
    quote = ""
    for ch in raw:
        if quote:
            buf.append(ch)
            if ch == quote:
                quote = ""
            continue
        if ch in "\"'" and depth > 0:
            quote = ch
            buf.append(ch)
        elif ch == "(":
            depth += 1
            buf.append(ch)
        elif ch == ")":
            depth = max(0, depth - 1)
            buf.append(ch)
        elif depth == 0 and (ch.isspace() or ch == ","):
            if buf:
                tokens.append("".join(buf))
                buf = []
        else:
            buf.append(ch)
    if buf:
        tokens.append("".join(buf))
    return tokens


def _unquote(item: str) -> str:
    item = item.strip()
    if len(item) >= 2 and item[0] == item[-1] and item[0] in "\"'":
        return item[1:-1]
    return item


def _is_top_level(line: str) -> bool:
    """次のトップレベルキー (値の範囲の終わり) になりうる行か。"""
    return bool(line.strip()) and not line[0].isspace() and not line.startswith(("#", "-"))


def _raw_value(frontmatter: list[str], idx: int, rest: str) -> str:
    """キーの値の生テキスト (キーの後ろから次のトップレベルキーまで。コメントも含む)。"""
    raw = [rest]
    for follow in frontmatter[idx + 1:]:
        if _is_top_level(follow):
            break
        raw.append(follow)
    return "\n".join(raw)


def parse_allowed_tools(frontmatter: list[str]) -> tuple[list[str], list[str]]:
    """frontmatter から `allowed-tools` の各付与と、読めなかった理由を取り出す。

    YAML の block list (`- X`)、flow list (`[X, Y]`。複数行も)、空白区切りの scalar
    (引用符付きも) を扱う。キーが無ければ付与は空 list (検査が読めない形なら理由は残る)。
    """
    shape = _shape_problem(frontmatter)
    problems: list[str] = [] if shape is None else [shape]
    # キーの読み方そのものの保険: トップレベルに `allowed-tools` の語があるのに、キーとして
    # 読めない行は FAIL にする (読めないキーは値の保険も素通りする)
    for line in frontmatter:
        if (
            _KEY_WORD_RE.search(line.split(":", 1)[0])
            and line[:1].strip()
            and not line.startswith("#")
            and not _KEY_RE.match(line)
        ):
            problems.append(f"`allowed-tools` のキーとして読めない行 `{line.strip()}`")
    key_lines = [i for i, line in enumerate(frontmatter) if _KEY_RE.match(line)]
    if not key_lines:
        return [], problems
    if len(key_lines) > 1:
        problems.append("`allowed-tools` のキーが 2 回以上ある (YAML では後勝ち)")
    idx = key_lines[-1]
    line = frontmatter[idx]
    rest = line[_KEY_RE.match(line).end():]
    raw_value = _raw_value(frontmatter, idx, rest)
    rest = _strip_comment(rest).strip()

    entries: list[str] = []
    follows = frontmatter[idx + 1:]
    if rest.startswith("["):
        # flow list: `]` が出るまで後続の行を連結する
        buf = rest
        consumed = 0
        while not buf.endswith("]") and consumed < len(follows):
            buf += " " + _strip_comment(follows[consumed]).strip()
            consumed += 1
        if buf.endswith("]"):
            entries.extend(_unquote(t) for t in _split_tokens(buf[1:-1]))
        else:
            problems.append("flow list `[` が閉じていない")
        follows = follows[consumed:]
    elif rest and rest not in ("|", ">", "|-", ">-"):
        entries.extend(_unquote(t) for t in _split_tokens(_unquote(rest)))
    # 続く行: 字下げされた list 項目か scalar の継続行
    for follow in follows:
        stripped = follow.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if not follow[0].isspace() and not _ITEM_RE.match(follow):
            break
        stripped = _strip_comment(stripped).strip()
        item = _ITEM_RE.match(stripped)
        if item:
            value = stripped[item.end():]
            if value:
                entries.append(_unquote(value))
        else:
            entries.extend(_unquote(t) for t in _split_tokens(_unquote(stripped)))

    entries = [e.strip() for e in entries]
    for entry in entries:
        if not _ENTRY_RE.fullmatch(entry):
            problems.append(f"解釈できない付与 `{entry}`")
        elif re.search(r"\s#", entry):
            # 括弧の中の ` #` も YAML ではコメントの始まりで、読みがずれる
            problems.append(f"付与の中に ` #` がある (YAML ではコメントになる) `{entry}`")
    if _BASH_WORD_RE.search(raw_value) and not any(
        e == "Bash" or e.startswith("Bash(") for e in entries
    ):
        problems.append("解析できない Bash の付与 (値に `Bash` があるが読み取れない)")
    return entries, problems


def violation(entry: str) -> str | None:
    """違反ならその理由、問題なければ None。"""
    if entry == "Bash":
        return "Bash 単独の付与 (すべての Bash コマンドが確認なしになる)"
    if entry.startswith("Bash(") and entry.endswith(")") and "*" in entry:
        return "Bash の付与にワイルドカード `*` を含む (完全一致の形だけを許す)"
    return None


def main() -> int:
    parser = argparse.ArgumentParser(add_help=True)
    parser.add_argument(
        "--root",
        default=None,
        help="検証対象の repo root (既定: このスクリプトの 1 つ上)",
    )
    args = parser.parse_args()
    explicit_root = args.root is not None
    root = pathlib.Path(
        args.root if explicit_root else pathlib.Path(__file__).resolve().parent.parent
    ).resolve()

    skills = sorted((root / "plugins").glob("*/skills/*/SKILL.md"))
    if not skills:
        # 検査対象が 0 件なら構造的に常に通る空チェックになるので fail にする
        print("ERROR: plugins/*/skills/*/SKILL.md が 1 件も見つかりません", file=sys.stderr)
        return 1

    failures: list[str] = []
    used_allow: set[tuple[str, str]] = set()
    for path in skills:
        rel = path.relative_to(root).as_posix()
        # symlink で範囲の外の実体を指す SKILL.md には、範囲の許可を効かせない
        real = path.resolve()
        real_root = root.resolve()
        real_rel = real.relative_to(real_root).as_posix() if real.is_relative_to(real_root) else ""
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            failures.append(f"{rel}: 読み取れません ({exc})")
            continue
        fm, fm_problems = _frontmatter_lines(text)
        if fm is None:
            # 開きの形でなければ理由は空 (skip)。閉じていなければ理由を FAIL にする
            failures.extend(f"{rel}: {p}" for p in fm_problems)
            continue
        entries, problems = parse_allowed_tools(fm)
        failures.extend(f"{rel}: {p}" for p in fm_problems + problems)
        for entry in entries:
            reason = violation(entry)
            if reason is None:
                continue
            covering = {
                a
                for a in ALLOWLIST
                if a[1] == entry and _allow_covers(a[0], rel) and _allow_covers(a[0], real_rel)
            }
            if covering:
                used_allow.update(covering)
                continue
            failures.append(f"{rel}: `{entry}` — {reason}")

    # 実体の無い許可リストは残さない (ワイルドカードを直したのに例外だけ残ると、
    # 後で同じ付与が戻っても黙って通ってしまう)。既定の root では、範囲に該当する付与が
    # 1 件も無ければ FAIL にする (1 件指定の許可は、その skill の rename・削除でも FAIL)。
    # --root で別のツリーを指したときだけ、範囲に該当する SKILL.md を検査した許可に
    # 限る (fixture のツリーでの誤検出を避ける)
    scanned = {p.relative_to(root).as_posix() for p in skills}
    for scope, entry in sorted(ALLOWLIST - used_allow):
        if explicit_root and not any(_allow_covers(scope, r) for r in scanned):
            continue
        failures.append(
            f"{scope}: ALLOWLIST の `{entry}` に対応する付与が無い (許可リストから外す)"
        )

    if failures:
        print("skill の allowed-tools の検査に失敗しました:", file=sys.stderr)
        for f in failures:
            print(f"  - {f}", file=sys.stderr)
        return 1
    print(f"OK: {len(skills)} 件の SKILL.md の allowed-tools に違反なし")
    return 0


if __name__ == "__main__":
    sys.exit(main())
