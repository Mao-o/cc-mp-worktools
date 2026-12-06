"""Reason text builder。

各 handler は本モジュールの builder のみを呼び、``permissionDecisionReason`` に
入れる文字列を直接組み立てない。文言の語彙ルール、除外案内 (`!<root 相対パス>` /
`!<basename>`) の展開を 1 箇所に集約する。

## 語彙ルール (H2)

| 関数族 | 末尾フレーズ | 用途 |
|---|---|---|
| ``make_deny`` 系 | 「block しました。」 | 機密確定一致 |
| ``ask_or_deny`` 系 | 「**確認のため一時停止します**」 | 判定不能だが機密の可能性。non-bypass=ask、bypass=deny |
| ``ask_or_allow`` 系 | 「**判定不能のため確認を挟みます (auto / bypass では通過)**」 | Bash の静的解析不能。autonomous で日常コマンドを止めない |

LLM 向けの文章であることを意識し、各 builder は **「現状の説明」+「LLM への
next action」** の 2 文構造を取る。「続行しますか？」のような人間 UI 語、
「管理者に連絡してください」のような LLM が取れない action は使わない。

## basename 展開

メッセージ末尾の hint は ``!<basename>`` を **実 basename に展開** して、LLM が
そのままコピペで ``patterns.local.txt`` に追記できる形にする。glob operand
(例: ``*.env*``) はそのまま basename として埋める。

0.24.0 から、project root 相対 path を確定できる経路 (Edit / Write の
``file_path``、Bash の literal operand) では **path 形** ``!<root 相対パス>``
(承認した 1 ファイルだけを外す) を既定として案内し、basename 形 (同名すべて)
は明示的な選択として併記する。glob operand / VCS pathspec (``HEAD:.env``) /
root 配下でない path / root 不明のときは basename 形だけを案内する
(``_exclude_hint`` の ``relpath`` 引数)。

0.19.0 から hint は ``[project:$CLAUDE_PROJECT_DIR]``
セクション配下への追記を **既定** として案内する (``_shared.patterns`` の
レシピ定数と共通、Stop hook の block reason も同じ)。ヘッダー無し行
(全プロジェクト共通) は明示的な選択にする。reason に絶対パスを出さない方針の
ため、ヘッダーは環境変数名のまま示し書き込む側が実パスに置き換える。

## 出力形式 (0.7.0 で plain text 化、0.10.0 で category 別 dispatch)

deny 系 reason は plain text の複数行で出す。0.4.2〜0.6.x では
``<GUARDRAIL_DENY tool reason guard>`` 構造化包装で「後段 hook が機械パースできる」
schema を提供していたが、worktools にそうした後段 hook が存在せず
overengineering だったため 0.7.0 で撤廃。``note:`` / ``matched_operand:`` /
``first_token:`` / ``basename:`` / ``suggested_keys:`` / ``extra_note:`` /
``suggestion:`` の各行を改行区切りで連結した plain text を返す。

0.10.0 で ``bash_deny`` を **first_token カテゴリ別 dispatch** に再編 (思想 2 =
block 時は意図を汲んだメッセージを返す)。9 カテゴリ (``read_full`` /
``read_partial`` / ``search`` / ``mutate`` / ``load`` / ``move`` / ``history`` /
``transfer`` / ``archive``) ごとに「想定意図 → 提供する情報・代替案」を切替え、
該当 dotenv ファイルの minimal info (鍵名・型・status・length・placeholder) を
``<DATA untrusted>`` 包装で reason 内に埋め込む。grep 系では operand から
env-var 名を抽出 (E4) し、dotenv parse 結果と照合した ``matched_pattern_keys``
を出す。failure (file 不在 / parse 失敗 / open 失敗) 時は generic reason に
降りる。

Read 側の ``<DATA untrusted="true">`` 包装と ``escape_data_tag`` は維持
(鍵名が LLM コンテキストに残るため最低限の包装防御として意味あり)。

0.20.0 で ``edit_deny`` を **kind 別 dispatch** に拡張 (E6)。書き込み先の状態
(``new`` / ``overwrite`` / ``symlink`` / ``special``) で note と代替案を切替え、
``overwrite`` では上書き対象の既存ファイルの minimal info を
``<DATA untrusted>`` 包装で埋め込む。**判定 (deny/ask/allow) は変えず、reason
文字列の情報量だけが変わる**のは 0.10.0 の bash_deny 拡張と同じ方針。

## reason の byte 予算

``core.output.MAX_REASON_BYTES`` (3KB) を超えた分は ``core.output._truncate``
が末尾から切る。切られて困る行 (除外案内) が末尾にあるため、**サイズが入力
依存で伸びるセクションを埋め込む builder は自分で予算内に収める**こと。
``edit_deny`` の minimal info がその実装例 (``_fit_data_block``)。
"""
from __future__ import annotations

import os
import re
import shlex
from typing import Callable, Iterable, Literal

from _shared.patterns import (
    EXCLUDE_SCOPE_WARNING,
    LOCAL_PATTERNS_DISPLAY_PATH,
    escape_glob,
    path_rule_for,
    PROJECT_SECTION_HEADER_HINT,
    PROJECT_SECTION_PLACEHOLDER_NOTE,
)
# reason の byte 予算。``core.output`` は typing しか import しないため循環しない。
# builder 側で予算を見るのは E6 (0.20.0) の minimal info 埋め込みだけで、
# ``_truncate`` による最終防御は従来どおり ``core.output`` 側に残る。
from core.output import MAX_REASON_BYTES

# 除外行を書き足す patterns.local.txt の preferred パス (表示用。実体の解決は
# ``_shared.patterns._resolve_local_patterns_path``、0.19.0 で _shared と共有)。
_LOCAL_PATTERNS_PATH = LOCAL_PATTERNS_DISPLAY_PATH


def _join_with_exclude_hint(
    lines: list[str],
    basename: str,
    literal_name: bool = False,
    relpath: str = "",
) -> str:
    """本文 + 除外案内を組み立てる。**案内は必ず全文残す** (0.23.0)。

    除外案内には「path 形は 1 ファイル / basename 形は同名すべて」
    「Read/Bash/Edit/Write の保護そのものが外れる」という影響範囲の開示が
    含まれる。``core.output._truncate`` は末尾から無条件に切るため、minimal
    info が大きいと **レシピ (``!.env``) だけ見えて警告が切れる**状態になっていた
    (30 キーの ``.env`` で実測: reason 3,071 byte、`保護そのものが外れます` が消失)。
    実行可能な除外コマンドを見せながら影響範囲を隠すのは informed consent の
    逆なので、可変長側 (minimal info) を先に削って案内の場所を確保する。

    ``relpath`` (0.24.0) は project root 相対 path。空でなければ path 形の
    レシピを既定として案内する (``_exclude_hint`` 参照)。

    ``_truncate`` 自体は最終防御としてそのまま残す (ここを通らない経路もあるため)。

    0.26.0: 予算超過時、``lines`` に埋め込まれた ``<DATA>``...``</DATA>``
    1 要素 (``_append_minimal_info`` が ``file_render`` をまるごと 1 行として
    追加したもの) を検出できれば ``_fit_data_block`` でその部分だけを折り畳む
    (``_fold_data_block``)。それ以外の固定行 (``note:`` / ``matched_operand:``
    等) には手を付けない。従来は ``lines`` 全体を末尾から盲目 byte cut して
    おり、``</DATA>`` 閉じタグや per-format の末尾 note (「実値は無い」の
    免責事項) を key 行の途中でちぎっていた (90 key の ``.env`` で実測)。
    埋め込みが無い、または折り畳んでも収まらない場合は従来どおりの盲目 cut に
    フォールバックする (安全側の最終防御は維持)。
    """
    hint = f"suggestion: {_exclude_hint(basename, literal_name, relpath)}"
    tail = "\n" + hint
    budget = MAX_REASON_BYTES - len(tail.encode("utf-8"))
    body = "\n".join(lines)

    if budget <= 0:
        # 案内だけで予算を超える異常ケース。本文を捨ててでも案内を優先する
        # (本文は情報提供、案内は安全側の判断材料)。
        return hint

    encoded = body.encode("utf-8")
    if len(encoded) > budget:
        folded = _fold_data_block(lines, budget)
        if folded is not None:
            body = folded
        else:
            marker = "\n...[truncated]"
            keep = budget - len(marker.encode("utf-8"))
            if keep <= 0:
                return hint
            cut = encoded[:keep]
            # UTF-8 の途中で切らない
            while cut and (cut[-1] & 0xC0) == 0x80:
                cut = cut[:-1]
            body = cut.decode("utf-8", errors="ignore") + marker

    return body + tail


def _fold_data_block(lines: list[str], budget: int) -> str | None:
    """埋め込み ``<DATA>``...``</DATA>`` 要素を検出できれば折り畳む (0.26.0)。

    ``lines`` の中に (``_append_minimal_info`` が足した) ``file_render`` 丸ごと
    1 要素として ``<DATA ...>`` で始まり ``</DATA>`` で終わる文字列があれば、
    その要素だけを ``_fit_data_block`` で ``budget`` に収める。それ以外の行
    (固定長の note: / matched_operand: 等) の byte 数を先に引いてから
    ``_fit_data_block`` へ渡すことで、閉じタグと末尾 note を保護したまま
    key 行だけを畳める。

    見つからない、または折り畳んでも ``budget`` に収まらない場合は ``None``
    (呼出側が旧来の盲目 byte cut にフォールバックする)。
    """
    data_idx = None
    for i, line in enumerate(lines):
        if line.startswith("<DATA ") and line.endswith(_DATA_CLOSING_TAG):
            data_idx = i
            break
    if data_idx is None:
        return None

    before = lines[:data_idx]
    after = lines[data_idx + 1:]
    fixed_cost = sum(_line_cost(x) for x in before + after)
    fitted = _fit_data_block(
        lines[data_idx], budget - fixed_cost, next_action=_OMIT_ACTION_USE_READ,
    )
    if not fitted:
        return None
    candidate = "\n".join(before + ["\n".join(fitted)] + after)
    if len(candidate.encode("utf-8")) > budget:
        # 概算 (行ごとの ``_line_cost``) の誤差が悪い方に転んだ極端なケース。
        # 折り畳みを諦めて呼出側の盲目 cut に委ねる (安全側)。
        return None
    return candidate


def fit_read_reason(reason: str, budget: int = MAX_REASON_BYTES) -> str:
    """Read handler 専用: ``<DATA>`` 包装済み reason を budget 以内に折り畳む
    (0.26.0)。

    Read の reason は ``engine.redact`` / ``engine.redact_large_file`` の
    出力そのもの (``<DATA>...</DATA>`` の 1 ブロックが reason 全体) で、
    Bash/Edit と違って周囲に他の固定行を持たない。したがって ``_fit_data_block``
    に budget をそのまま渡せばよい。

    予算超過時、以前は ``core.output._truncate`` の盲目 byte cut だけに
    頼っており、90 key の ``.env`` を Read すると ``</DATA>`` 閉じタグと
    「実値は無い」の末尾 note が key 行の途中で失われていた (Bash 側 0.23.0
    の除外案内保護と同型の欠落が、Read には全く存在しなかった)。

    ``next_action`` を付けない (空文字既定): Bash/Edit の呼出元には「Read
    tool でこの絶対パスを読めば続きが見える」が真だが、**この関数自体が
    Read の reason を組んでいる**ため、Read の中で Read を勧めるのは
    自己参照で無意味 (かつ事実として何も増えない)。

    折り畳んでも中身ゼロ (header 3 行のみ) になるほど極端なケース
    (basename が極端に長い等) では折り畳みを諦め、**入力をそのまま返す**。
    最終的に ``core.output.make_deny`` の ``_truncate`` が最終防御として
    働くので、verdict や「何かしらの reason が返る」保証は崩れない —
    変わるのは折り畳みで得られたはずの追加の情報量だけ。
    """
    if len(reason.encode("utf-8")) <= budget:
        return reason
    fitted = _fit_data_block(reason, budget)
    if not fitted:
        return reason
    return "\n".join(fitted)


def _basename_of(operand: str) -> str:
    """operand から ``!<name>`` 用の basename を抽出する。

    通常 path は ``os.path.basename`` の結果。VCS pathspec (``HEAD:.env``) や
    リモート pathspec (``user@host:path/.env``) はコロン後尾の最終要素を抽出
    (``os.path.basename`` は ``:`` を区切り文字として扱わないため自前で行う)。
    URI (``file://.env``) は ``os.path.basename`` の ``/`` 区切りで処理される。
    末尾 ``/`` のディレクトリ系は basename が空になるので、その場合は operand
    全体を返す (例: ``foo/`` → ``foo/``)。
    """
    if not operand:
        return ""
    base = os.path.basename(operand)
    if not base:
        # 末尾 / で basename が空のケース
        return operand
    # VCS / リモート pathspec の ``:`` 後尾を取り出す
    if ":" in base:
        tail = base.rsplit(":", 1)[1]
        if tail:
            return tail
    return base


def _sanitize_for_inline(text: str) -> str:
    """reason 文中に埋め込む文字列のうち、Markdown backtick 衝突を防ぐ。

    `!<name>` を backtick で囲って表示するため、name 内の backtick を削る。
    削る方針は escape ではなく drop (LLM 向け表示で見やすさを優先)。
    """
    return text.replace("`", "")


def _exclude_hint(
    basename: str, literal_name: bool = False, relpath: str = ""
) -> str:
    """``patterns.local.txt`` への除外行追加案内を返す。

    basename が空なら一般化された hint。空でなければ ``!<basename>`` を埋め込む。

    ``relpath`` (project root 相対 path、0.24.0) が空でなければ **path 形**
    ``!<relpath>`` (承認した 1 ファイルだけを外す) を既定として案内し、
    basename 形は「同名ファイルをすべて外したい場合だけ」の明示的な選択として
    併記する。relpath が無い (root 不明 / root 配下でない / glob operand /
    VCS pathspec) ときは従来どおり basename 形だけを案内し、path 形を案内
    できない旨を添える (影響範囲の開示 ``EXCLUDE_SCOPE_WARNING`` は両形を
    説明しているので、読み手が basename 形の広さを知らずに書くことはない)。

    0.19.0: ``[project:$CLAUDE_PROJECT_DIR]`` セクション配下
    への追記を既定として案内する。0.18.0 まではヘッダー無し行 (= 全プロジェクト
    共通) だけを案内していたため、あるプロジェクトで承認した除外が他プロジェクト
    にも無条件で効く側 (0.15.0 が ``[project:]`` セクションで防ごうとした事故) に
    既定で誘導していた。絶対パスは reason に出さない方針のため、ヘッダーは
    ``$CLAUDE_PROJECT_DIR`` の変数名で示し、書き込む側が実パスに置き換える。
    """
    if basename:
        # ``literal_name`` のときだけ fnmatch のメタ文字を escape する。
        #
        # Read / Edit / Stop の basename は実ファイル名なので、``key[1].pem`` の
        # ような名前をそのまま出すとレシピが別物になる (自身にマッチせず
        # ``key1.pem`` を巻き込む)。一方 Bash の operand は
        # ``cat .env*`` のように**ユーザーが書いた glob** でありうるので、
        # そこを escape すると意図した glob 除外が壊れる。
        rule = escape_glob(basename) if literal_name else basename
        entry = f"`!{_sanitize_for_inline(rule)}`"
        # スコープ修飾は EXCLUDE_SCOPE_WARNING 側が説明するので、ここでは
        # 名前だけを示す ([project:] は rule の読込先を決めるだけで、
        # 読み込まれた後は絶対パス全部に効くため「このプロジェクト内」は誤り)。
        scope = f"`{_sanitize_for_inline(basename)}` という名前のファイル"
    else:
        entry = "除外行 (`!<basename>`)"
        scope = "同名のファイル"

    if relpath:
        # path 形は実ファイルの root 相対 path (glob ではない) なので常に
        # literal 化する。``/`` は ``escape_glob`` の対象外なのでそのまま残る。
        # root 直下のファイル (``.env``) は ``path_rule_for`` が先頭 ``/`` を
        # 付けて path 形を保つ (``!.env`` だと basename 形に化ける、Codex R1 P1)。
        path_entry = (
            f"`!{_sanitize_for_inline(escape_glob(path_rule_for(relpath)))}`"
        )
        target = f"{path_entry} (この 1 ファイルだけ)"
        alt = f"同名ファイルをすべて外したい場合だけ {entry} にします。"
    else:
        target = entry
        # 短く保つ (byte 予算。理由の詳細は docs/PATTERNS.md に任せる)
        alt = (
            "(root 相対 path を確定できないため path 形は案内できません。)"
            if basename
            else ""
        )
    return (
        "恒久的に許可したい場合は、ユーザーの承認を得た上で "
        f"`{_LOCAL_PATTERNS_PATH}` の `{PROJECT_SECTION_HEADER_HINT}` "
        f"セクション配下に {target} を追加してください "
        f"({PROJECT_SECTION_PLACEHOLDER_NOTE})。{alt}"
        f"{EXCLUDE_SCOPE_WARNING.format(scope=scope)}"
        "承認なしに自分で追加しないこと。"
    )


# -- Bash deny dispatcher (0.10.0, E3 + E4) ------------------------------

# first_token → category マップ。E3 で導入したカテゴリ別 dispatcher の中核。
# 未知 first_token は ``"generic"`` カテゴリにフォールバック。
_BASH_DENY_CATEGORY: dict[str, str] = {
    # read_full: ファイル全体を閲覧。Read 同等 minimal info を返す。
    "cat": "read_full",
    "less": "read_full",
    "more": "read_full",
    "bat": "read_full",
    "xxd": "read_full",
    "od": "read_full",
    "hexdump": "read_full",
    "base64": "read_full",
    # read_partial: 先頭/末尾。-n N の値で鍵 list を絞る。
    "head": "read_partial",
    "tail": "read_partial",
    # search: grep family。E4 で pattern 抽出 + matched_pattern_keys。
    "grep": "search",
    "rg": "search",
    "ag": "search",
    "ack": "search",
    "egrep": "search",
    "fgrep": "search",
    # mutate: 加工。実行不可だが minimal info を返す。
    "awk": "mutate",
    "sed": "mutate",
    # load: shell load。direnv / dotenv-cli を推奨。
    "source": "load",
    ".": "load",
    # move: コピー / 移動。secrets manager 推奨。
    "cp": "move",
    "mv": "move",
    # history: git 経由の参照 / 操作。0.19.0 で subcommand 別に文面を分ける
    # (show / diff / log = 閲覧、add / mv / rm / restore = 操作)。
    "git": "history",
    # transfer: ネット越し転送。強く非推奨。
    "curl": "transfer",
    "wget": "transfer",
    "scp": "transfer",
    "rsync": "transfer",
    # archive: アーカイブ。--exclude で除外を推奨。
    "tar": "archive",
    "zip": "archive",
    "gzip": "archive",
}


def _category_for_first_token(first_token: str) -> str:
    """first_token を 9 カテゴリ + ``generic`` に解決する。"""
    return _BASH_DENY_CATEGORY.get(first_token, "generic")


def _common_meta_lines(first_token: str, operand: str) -> list[str]:
    """``matched_operand:`` / ``first_token:`` の共通 meta 行を返す。"""
    lines: list[str] = []
    if operand:
        lines.append(f"matched_operand: {operand}")
    if first_token:
        lines.append(f"first_token: {first_token}")
    return lines


# ``render_for_bash`` が minimal info を作れなかった理由 (kind) →
# (reason 行に載せるラベル, LLM が次に取れる action)。
#
# 0.15.0 以前は ``file_render`` が空のとき minimal info セクションを **黙って
# 省略** していた。情報も next action も無い deny reason を受け取ったモデルは、
# Read への切替ではなく **別コマンドでの迂回** に倒れる (2026-08-17 実観測)。
# 不在は必ず明示し、kind ごとの next action を添える。
_MINIMAL_INFO_UNAVAILABLE: dict[str, tuple[str, str]] = {
    "unresolved": (
        "operand path が hook の cwd から解決できなかった",
        "Read tool に **絶対パス** を渡してください (同じ minimal info が"
        "返ります)。同一コマンド内の先行 `cd` は hook 側の cwd に反映されない"
        "ため、相対パスのままでは解決できません。",
    ),
    "not_regular": (
        "通常ファイルではない (symlink / 特殊ファイル)",
        "symlink 先が意図した参照かを確認したうえで、Read tool に実体の"
        "絶対パスを渡してください。",
    ),
    "stat_failed": (
        "ファイル状態の確認に失敗した (権限 / IO)",
        "ファイルの存在と権限を確認してください。",
    ),
    "open_failed": (
        "安全な open に失敗した (権限 / symlink 検知)",
        "ファイルの存在と権限を確認してください。",
    ),
    "redact_failed": (
        "内容の解析に失敗した (想定外の形式)",
        "鍵名一覧は取得できません。ファイル形式をユーザーに確認してください。",
    ),
    "normalize_failed": (
        "operand path の正規化に失敗した",
        "パス文字列の異常 (NUL バイト等) を確認してください。",
    ),
    "no_operand": (
        "operand path を特定できなかった",
        "Read tool に **絶対パス** を渡してください。",
    ),
}

# 未知 kind / kind 未指定のときの汎用フォールバック。
_MINIMAL_INFO_UNAVAILABLE_DEFAULT = (
    "理由不明",
    "Read tool に **絶対パス** を渡すと同じ minimal info が得られます。",
)


# project root 基準で再解決したときのラベルと注記 (0.16.0)。
# ``cwd`` 基準では見つからなかったので、**別ディレクトリの同名ファイル**を
# 読んでいる可能性がある。候補である旨と確定手段を必ず添える。
_PROJECT_ROOT_LABEL = (
    "minimal info (Read 同等 / cwd では解決できず project root 基準で"
    "解決した候補):"
)
_PROJECT_ROOT_CAVEAT = (
    "suggestion: 上記は $CLAUDE_PROJECT_DIR (project root) 基準で解決した"
    "ファイルの情報です。同一コマンド内の先行 `cd` 等で実際の対象が別"
    "ディレクトリの同名ファイルである可能性があります。確実に対象を特定したい"
    "場合は Read tool に **絶対パス** を渡してください。"
)


def _resolved_base_line(resolved_base: str) -> str | None:
    """``resolved_base:`` 行を返す (空なら None)。

    「候補です」と書くだけでは、読み手は **実際に取り違えたのか** を確認でき
    ない。解決基準にした project root の basename を 1 要素だけ出して、自分が
    意図したディレクトリ名と突き合わせられるようにする。絶対 path は出さない
    (``matched_operand`` が相対 path を出す現行方針の範囲に収める)。
    """
    if not resolved_base:
        return None
    safe = _sanitize_for_inline(resolved_base)
    return f"resolved_base: {safe}/ ($CLAUDE_PROJECT_DIR の basename)"


def _append_minimal_info(
    lines: list[str],
    file_render: str,
    render_status: str = "",
    resolved_base: str = "",
) -> None:
    """``minimal info (Read 同等):`` ラベルと file_render の中身を追加する。

    ``file_render`` は ``redaction.file_render.render_for_bash`` が返す
    ``<DATA untrusted>`` 包装込みの文字列。``render_status`` は同関数の 3 番目の
    戻り値をそのまま渡す。

    - 成功 (``render_status == ""``): 従来どおりのラベル + 中身
    - project root 再解決 (``"project_root"``): 候補である旨のラベル + 注記
    - 失敗 (それ以外): **黙って省略せず** ``minimal info: unavailable (<理由>)``
      と kind 別 next action を出す (silent degradation 対策)
    """
    if file_render:
        if render_status == "project_root":
            lines.append(_PROJECT_ROOT_LABEL)
            base_line = _resolved_base_line(resolved_base)
            if base_line:
                lines.append(base_line)
            lines.append(file_render)
            lines.append(_PROJECT_ROOT_CAVEAT)
        else:
            lines.append("minimal info (Read 同等):")
            lines.append(file_render)
        return
    label, action = _MINIMAL_INFO_UNAVAILABLE.get(
        render_status, _MINIMAL_INFO_UNAVAILABLE_DEFAULT
    )
    lines.append(f"minimal info: unavailable ({label})")
    lines.append(f"suggestion: {action}")


# ``matched_pattern_keys:`` / ``nomatch_pattern_keys:`` / ``pattern_keys:`` に
# 並べる鍵名の上限 (0.32.0、内部バックログ)。
#
# この 3 行は **1 行が可変長**で、grep pattern が多数の env-var 名を含むと
# 1 行だけで 3KB 予算を食い潰す。``_fold_data_block`` は「``<DATA>`` 要素以外の
# 行の byte 数を先に引く」設計なので、固定側が予算を超えると折り畳み予算が
# 負になり、結局 ``_join_with_exclude_hint`` の盲目 cut に落ちる (実測: 300 鍵の
# grep で ``</DATA>`` も末尾 note も消え ``...[truncated]`` のまま)。鍵名の
# エコーは ``<DATA>`` ブロック内の明細行と重複する情報なので、ここを畳んで
# 明細行と閉じタグに予算を回す。
#
# 20 件は ``_shared.patterns.exclude_recipe_lines`` の limit と同じ値
# (「一覧として読める上限」の既存感覚に合わせる)。畳んだときは必ず件数を
# 出す (黙って消すと何件見ていないのか分からない)。
_PATTERN_KEYS_LIMIT = 20


def _format_pattern_key_list(names: list[str]) -> str:
    """鍵名リストを ``[A, B, ... (N more)]`` の形に畳んで返す (0.32.0)。"""
    if len(names) <= _PATTERN_KEYS_LIMIT:
        return f"[{', '.join(names)}]"
    shown = names[:_PATTERN_KEYS_LIMIT]
    return f"[{', '.join(shown)}, ... ({len(names) - _PATTERN_KEYS_LIMIT} more)]"


# read_partial が鍵行の後に置く免責 note。``redaction.dotenv.format_dotenv`` の
# 末尾 note と同文で、``<DATA>`` ブロック内の固定 tail として保護される
# (``_fit_data_block_core`` の ``protect_note``)。
_KEYS_ONLY_NOTE = (
    "note: real values are not in context. only key names, type, prefix,"
    " length, status tags, and placeholder hints are returned."
)


def _rewrap_data_block(
    file_render: str,
    detail_lines: list[str],
    tail_notes: Iterable[str] = (),
) -> str | None:
    """``file_render`` の ``<DATA>`` 包装を再利用して別の本文で 1 ブロック組む
    (0.32.0、内部バックログ)。

    ``dotenv_info`` を直接展開する経路 (read_partial / search) は鍵行を
    ``<DATA>`` 包装**なしで** ``lines`` に並べていたため、``_fold_data_block``
    が折り畳み対象を見つけられず、3KB 予算超過時は ``_join_with_exclude_hint``
    の盲目 byte cut に落ちていた (閉じタグ・末尾 note・除外案内が鍵行の途中で
    ちぎれる。0.26.0 の折り畳みがこの 2 経路には効いていなかった)。鍵行を
    1 つの ``<DATA>`` ブロックに包み直すことで同じ折り畳み経路に乗る。

    包装を自前で組み立てず ``file_render`` (= ``redaction.engine.build_reason``
    の出力) の header 3 行と閉じタグを**そのまま流用**するのは、``core`` から
    ``redaction`` を import すると依存が逆流するため
    (``redaction.file_render`` が ``core.safepath`` を使っている。
    ``_KEYONLY_SCAN_MARKER`` を両側に置いているのと同じ制約)。guard marker と
    sanitize 済み basename を持つ本物の header を使うので、包装の意味論は
    Read 経路と同一になる。

    Args:
        file_render: 同じファイルの ``<DATA>`` 包装済み minimal info。
            この 2 経路では ``dotenv_info`` が非 None なら必ず非空
            (``render_for_bash`` は両方を同時に返す)。
        detail_lines: ブロック内に並べる明細行 (2 space インデント前提)。
        tail_notes: 閉じタグの直前に置く ``note:`` 行 (折り畳みで
            ``_MAX_TAIL_NOTES`` 本まで固定 tail として保護される)。

    Returns:
        組み直した 1 ブロック。``file_render`` が想定の形でなければ ``None``
        (呼出側は従来どおり包装なしで並べる = 挙動不変)。
    """
    if not file_render:
        return None
    lines = file_render.split("\n")
    if len(lines) <= _DATA_HEADER_LINES:
        return None
    if not lines[0].startswith("<DATA ") or lines[-1] != _DATA_CLOSING_TAG:
        return None
    header = lines[:_DATA_HEADER_LINES]
    return "\n".join(
        header + list(detail_lines) + list(tail_notes) + [_DATA_CLOSING_TAG]
    )


def _append_project_root_caveat(
    lines: list[str],
    render_status: str,
    resolved_base: str = "",
) -> None:
    """``dotenv_info`` を直接展開する経路 (read_partial / search) 用の注記。

    それらは ``_append_minimal_info`` を通らずに鍵行を出すため、project root
    再解決だった場合の判別行 + 候補注記をここで別途付ける。
    """
    if render_status != "project_root":
        return
    base_line = _resolved_base_line(resolved_base)
    if base_line:
        lines.append(base_line)
    lines.append(_PROJECT_ROOT_CAVEAT)


# head / tail の ``-n N`` / ``-N`` / ``--lines=N`` を抽出するための regex 一覧
# (上から順に match を試す)。``-N`` (BSD-style) は単独の ``-`` 後に数値が続く形。
_HEAD_TAIL_N_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"(?:^|\s)-n\s+(\d+)\b"),
    re.compile(r"--lines=(\d+)\b"),
    re.compile(r"(?:^|\s)-(\d+)\b"),
)

# default 行数 (``head`` / ``tail`` 共通の慣習)。``-n`` 抽出失敗時の fallback。
_HEAD_TAIL_N_DEFAULT = 10


def _extract_head_tail_n(command: str, default: int = _HEAD_TAIL_N_DEFAULT) -> int:
    """``head`` / ``tail`` の行数指定を command 文字列から読む。

    抽出失敗または値が想定外 (1〜10000) なら ``default``。
    """
    if not command:
        return default
    for pattern in _HEAD_TAIL_N_PATTERNS:
        m = pattern.search(command)
        if m:
            try:
                n = int(m.group(1))
            except ValueError:
                continue
            if 1 <= n <= 10000:
                return n
    return default


def _format_dotenv_key_line(k: dict) -> str:
    """``redact_dotenv`` の 1 key dict を 1 行表示用に整形する。

    ``redaction.dotenv.format_dotenv`` の表示と整合させるが、こちらは Bash
    deny の result セクションで個別キーを展開する用途。
    """
    name = k["name"]
    type_part = f"<type={k['type']}"
    if k.get("prefix"):
        type_part += f' prefix="{k["prefix"]}"'
    type_part += ">"
    status_part = "  ".join(k.get("status", []))
    line = f"  {name}  {type_part}  {status_part}"
    if "<empty>" not in k.get("status", []):
        line += f"  length={k.get('length', 0)}"
    if k.get("placeholder"):
        line += f'  matched="{k["placeholder"]}"'
    return line


def _suggestion_other_keys(dotenv_info: dict | None) -> str | None:
    """dotenv_info から ``<placeholder>`` / ``<empty>`` を持つキー数を集計し、
    「他の鍵も見直してください」の suggestion 文を返す。該当なしなら None。
    """
    if not dotenv_info:
        return None
    info_keys = dotenv_info.get("keys", [])
    ph = sum(1 for k in info_keys if "<placeholder>" in k.get("status", []))
    em = sum(1 for k in info_keys if "<empty>" in k.get("status", []))
    if not (ph or em):
        return None
    parts: list[str] = []
    if ph:
        parts.append(f"{ph} 件の <placeholder>")
    if em:
        parts.append(f"{em} 件の <empty>")
    return (
        "API 失敗の調査なら、上記以外に "
        + " / ".join(parts)
        + " のキーも見直してください。"
    )


# -- Bash deny category builders (0.10.0) --------------------------------


def _bash_deny_read_full(
    *,
    first_token: str,
    operand: str,
    command: str,
    file_render: str,
    dotenv_info: dict | None,
    grep_keys: list[str] | None,
    render_status: str,
    resolved_base: str,
    relpath: str = "",
) -> str:
    """``cat`` / ``less`` / ``more`` / ``bat`` / ``xxd`` / ``od`` / ``hexdump``
    / ``base64`` 等、ファイル全体を閲覧する意図の deny reason。"""
    basename = _basename_of(operand)
    note = (
        f"Bash コマンド ({first_token}) で機密ファイル ({operand}) の"
        "全体を閲覧しようとしたため block しました。"
        "値の LLM コンテキスト混入を防ぐため block 固定です。"
    )
    lines: list[str] = [f"note: {note}"]
    lines.extend(_common_meta_lines(first_token, operand))
    # 0.16.0: 「Read tool を使ってください」は **minimal info を出せなかった
    # ときだけ** 出す (`_append_minimal_info` の unavailable 分岐が担当)。
    # info を出せているのに Read を勧めるのは、同じ情報を取り直させるだけの
    # 往復の無駄になるため。
    _append_minimal_info(lines, file_render, render_status, resolved_base)
    return _join_with_exclude_hint(lines, basename, relpath=relpath)


def _bash_deny_read_partial(
    *,
    first_token: str,
    operand: str,
    command: str,
    file_render: str,
    dotenv_info: dict | None,
    grep_keys: list[str] | None,
    render_status: str,
    resolved_base: str,
    relpath: str = "",
) -> str:
    """``head`` / ``tail`` の deny reason。``-n N`` の値で鍵 list を絞る。"""
    basename = _basename_of(operand)
    is_tail = first_token == "tail"
    label = "末尾" if is_tail else "先頭"
    n = _extract_head_tail_n(command)
    note = (
        f"Bash コマンド ({first_token}) で機密ファイル ({operand}) の"
        f"{label} {n} 行を確認しようとしたため block しました。"
    )
    lines: list[str] = [f"note: {note}"]
    lines.extend(_common_meta_lines(first_token, operand))
    if dotenv_info is not None:
        info_keys = dotenv_info.get("keys", [])
        total = len(info_keys)
        if is_tail:
            shown = info_keys[-n:] if n < total else list(info_keys)
        else:
            shown = info_keys[:n]
        # 総数の見出しは **ブロックの外** に置く (0.32.0)。ブロック内に入れると
        # ``entries:`` 相当の総数が「切り出した件数」になってしまい、折り畳み
        # マーカーの件数計算 (``_omit_count``) と噛み合わなくなる。
        lines.append(f"keys ({label} {n}, 全 {total} 件):")
        key_lines = [_format_dotenv_key_line(k) for k in shown]
        block = _rewrap_data_block(file_render, key_lines, [_KEYS_ONLY_NOTE])
        if block is not None:
            lines.append(block)
        else:
            # ``file_render`` が想定の ``<DATA>`` 形でない場合は従来どおり
            # 素で並べる (包装できないだけで情報は落とさない)。
            lines.extend(key_lines)
            lines.append(_KEYS_ONLY_NOTE)
        _append_project_root_caveat(lines, render_status, resolved_base)
    else:
        _append_minimal_info(lines, file_render, render_status, resolved_base)
    return _join_with_exclude_hint(lines, basename, relpath=relpath)


def _bash_deny_search(
    *,
    first_token: str,
    operand: str,
    command: str,
    file_render: str,
    dotenv_info: dict | None,
    grep_keys: list[str] | None,
    render_status: str,
    resolved_base: str,
    relpath: str = "",
) -> str:
    """``grep`` / ``rg`` / ``ag`` / ``ack`` / ``egrep`` / ``fgrep`` の deny reason。

    E4 で導入: ``grep_keys`` (extract_grep_keys の結果) と ``dotenv_info["keys"]``
    の照合で ``matched_pattern_keys`` を出す。pattern 抽出も照合も成立しない
    ときは全鍵 list の minimal info に降りる。
    """
    basename = _basename_of(operand)
    note = (
        f"Bash コマンド ({first_token}) で機密ファイル ({operand}) を"
        "検索しようとしたため block しました。"
        "検索結果に値の一部が含まれて LLM コンテキストに露出するリスクがあります。"
    )
    lines: list[str] = [f"note: {note}"]
    lines.extend(_common_meta_lines(first_token, operand))

    used_pattern_keys = False
    if grep_keys:
        if dotenv_info is not None:
            keys_by_name = {k["name"]: k for k in dotenv_info.get("keys", [])}
            matched = [name for name in grep_keys if name in keys_by_name]
            nomatched = [name for name in grep_keys if name not in keys_by_name]
            if matched:
                used_pattern_keys = True
                lines.append(
                    f"matched_pattern_keys: {_format_pattern_key_list(matched)}"
                )
                lines.append("result:")
                # 0.32.0: 明細行を ``<DATA>`` ブロックに包み、予算超過時に
                # 0.26.0 の折り畳み経路へ乗せる (包めなければ従来どおり素で
                # 並べる)。免責 note は header 2 行目 (``NOTE: ... Real values
                # are NOT in context.``) が担うので別に足さない。
                match_lines = [
                    _format_dotenv_key_line(keys_by_name[name]) for name in matched
                ]
                block = _rewrap_data_block(file_render, match_lines)
                if block is not None:
                    lines.append(block)
                else:
                    lines.extend(match_lines)
            if nomatched:
                used_pattern_keys = True
                lines.append(
                    f"nomatch_pattern_keys: {_format_pattern_key_list(nomatched)}"
                )
        else:
            used_pattern_keys = True
            lines.append(f"pattern_keys: {_format_pattern_key_list(grep_keys)}")

    # 0.16.0: ``pattern_keys:`` のエコー (dotenv parse なしで grep pattern を
    # 返しただけ) は実情報ゼロなので、``used_pattern_keys`` が True でも
    # file_render が空なら unavailable を明示する。
    if not file_render:
        _append_minimal_info(lines, "", render_status, resolved_base)
    elif not used_pattern_keys:
        _append_minimal_info(lines, file_render, render_status, resolved_base)
    else:
        # matched_pattern_keys 経路は minimal info を出さないので注記だけ付ける。
        _append_project_root_caveat(lines, render_status, resolved_base)

    other = _suggestion_other_keys(dotenv_info)
    if other:
        lines.append(f"suggestion: {other}")
    return _join_with_exclude_hint(lines, basename, relpath=relpath)


def _bash_deny_mutate(
    *,
    first_token: str,
    operand: str,
    command: str,
    file_render: str,
    dotenv_info: dict | None,
    grep_keys: list[str] | None,
    render_status: str,
    resolved_base: str,
    relpath: str = "",
) -> str:
    """``awk`` / ``sed`` の deny reason。加工は実行できないが minimal info は返す。"""
    basename = _basename_of(operand)
    note = (
        f"Bash コマンド ({first_token}) で機密ファイル ({operand}) を"
        "加工 (テキスト処理) しようとしたため block しました。"
        "加工結果の出力に値が含まれて LLM コンテキストに露出するリスクがあります。"
    )
    lines: list[str] = [f"note: {note}"]
    lines.extend(_common_meta_lines(first_token, operand))
    _append_minimal_info(lines, file_render, render_status, resolved_base)
    # 0.16.0: 「上記 minimal info を確認してください」は info を出せたときのみ。
    # 空のときに書くと存在しない情報を指す dangling reference になる。
    refer_info = (
        "鍵名・型・状態は上記 minimal info を確認してください。"
        if file_render
        else ""
    )
    lines.append(
        f"suggestion: 加工は実行できません。{refer_info}"
        " 値の置換が目的なら、対象ファイルを直接編集する代わりに別ファイルへの"
        " patch / diff 適用を検討してください。"
    )
    return _join_with_exclude_hint(lines, basename, relpath=relpath)


# ``load`` の suggestion 前半 (format 軸)。既定は「direnv か dotenv-cli を
# 使え」だが、operand が ``.envrc`` ファミリ (``*.envrc``、大文字小文字問わず)
# のときは的外れになる: (a) 「direnv を使え」が対象ファイルそのものを勧める
# 同語反復になる (b) dotenv-cli は静的な ``KEY=value`` 用パーサで、条件分岐や
# `use flake` を書ける .envrc の shell script という性質と合わない
# (_bash_deny_move と同じ class の問題、0.29.1、内部バックログ)。
#
# family の中でも、direnv が実際に自動発見・自動 load するのは **literal
# ``.envrc``** だけ (マージ前レビューの指摘)。``foo.envrc`` /
# ``.ENVRC`` のような非 literal な family には direnv hook 経由の自動読込を
# 案内すると実態と合わないため、3 分岐にする:
#
# - 非 family (``.env`` 等): 既定 (direnv / dotenv-cli)
# - family だが非 literal (``foo.envrc`` / ``.ENVRC``): shell script 扱いに
#   留め、direnv 自動発見の対象外である旨だけ伝える (自動読込は勧めない)
# - literal ``.envrc``: 上記に加えて direnv hook 経由の自動読込を案内する
#
# byte 数は既定文言と揃えている (``TestBashLoadEnvrcSuggestionByteBudget`` 参照)。
_BASH_LOAD_SUGGESTION_FORMAT_DOTENV = (
    "環境変数として読み込みたいなら direnv (`.envrc`) や"
    " dotenv-cli の利用を推奨します。"
)
_BASH_LOAD_SUGGESTION_FORMAT_ENVRC = (
    "`.envrc` は direnv 側の hook (`direnv allow` 後の自動 load) 経由で"
    "読み込んでください。"
)
# マージ前レビューの指摘: 旧版は末尾に「明示的に実行してください。」を付けて
# いたが、これは今まさに deny した ``source`` / ``.`` そのものを実行しろという
# 自己矛盾の案内だった。文言を削り、隔離された安全な代替 (1Password CLI 等、
# 後段の共通 suggestion に既にある) だけを残す。
_BASH_LOAD_SUGGESTION_FORMAT_ENVRC_FAMILY = (
    "shell script のため direnv 対象外 (`.envrc` のみ自動発見)。"
)


def _bash_deny_load(
    *,
    first_token: str,
    operand: str,
    command: str,
    file_render: str,
    dotenv_info: dict | None,
    grep_keys: list[str] | None,
    render_status: str,
    resolved_base: str,
    relpath: str = "",
    is_envrc: bool = False,
    is_direnv_literal: bool = False,
) -> str:
    """``source`` / ``.`` の deny reason。direnv / dotenv-cli を推奨。

    前半の代替案は 3 分岐 (マージ前レビューの指摘): ``is_envrc``
    (family) が False なら既定、True かつ ``is_direnv_literal`` が False なら
    「family だが direnv の自動発見対象外」、True かつ True なら literal
    ``.envrc`` 前提の direnv hook 案内。両フラグとも呼出側 (``bash_handler``)
    が判定して渡す (``_bash_deny_move`` と同じ分担)。
    """
    basename = _basename_of(operand)
    note = (
        f"Bash コマンド ({first_token}) で機密ファイル ({operand}) を"
        "shell に load しようとしたため block しました。"
        "load された値は env として LLM が観察可能な範囲に露出するリスクがあります。"
    )
    lines: list[str] = [f"note: {note}"]
    lines.extend(_common_meta_lines(first_token, operand))
    _append_minimal_info(lines, file_render, render_status, resolved_base)
    if is_direnv_literal:
        format_clause = _BASH_LOAD_SUGGESTION_FORMAT_ENVRC
    elif is_envrc:
        format_clause = _BASH_LOAD_SUGGESTION_FORMAT_ENVRC_FAMILY
    else:
        format_clause = _BASH_LOAD_SUGGESTION_FORMAT_DOTENV
    lines.append(
        f"suggestion: {format_clause}"
        " 1Password CLI / pass / git-secret 経由の secret 読込でも代替できます。"
    )
    return _join_with_exclude_hint(lines, basename, relpath=relpath)


# ``move`` の suggestion 後半 (format 軸)。``.envrc`` ファミリ (``*.envrc``、
# 大文字小文字問わず。direnv 用 shell script) は .env.example 派生の対象では
# ない (テンプレート慣習は ``<basename>.example``) ため、edit_deny 側
# (``_edit_overwrite_format_clause_envrc`` 等) と同じ理由で専用文面を持つ
# (0.29.1、内部バックログ)。``core.messages`` は redaction 層に依存しない
# 方針を保つため、判定 (``engine.is_envrc_basename``) は
# ``bash_handler._build_deny_response`` 側で行い、結果だけ ``is_envrc`` として
# 受け取る (edit_deny / edit_handler と同じ分担)。
#
# マージ前レビューの指摘: 0.29.1 の途中版はこの clause を basename から動的に
# 派生させ (``<basename>.example`` + ``cp`` コマンド文字列) ていたが、生成物の
# 表面 (quote / glob / operand のディレクトリ保持 / オプション終端) ごとに
# 新しい指摘が出て収束しなかったため、**basename に依存しない固定文言に
# 戻した**。テンプレート名の対応関係は operand 行 (``matched_operand:``) から
# LLM が復元できるので、実コマンドを組み立てる必要はない。
# byte 数は既定文言と揃えている (``TestBashMoveEnvrcSuggestionByteBudget``
# 参照)。予算 (+15 byte) に収めるため、説明的な長い言い回しは採らない。
_BASH_MOVE_SUGGESTION_FORMAT_DOTENV = (
    " `.env.example` 派生で運用するなら `cp .env.example .env.local` の"
    "方向で代替できます。"
)
_BASH_MOVE_SUGGESTION_FORMAT_ENVRC = (
    " `<元ファイル名>.example` 派生で運用するなら、そこから複製する"
    "方向で代替できます。"
)


def _bash_deny_move(
    *,
    first_token: str,
    operand: str,
    command: str,
    file_render: str,
    dotenv_info: dict | None,
    grep_keys: list[str] | None,
    render_status: str,
    resolved_base: str,
    relpath: str = "",
    is_envrc: bool = False,
) -> str:
    """``cp`` / ``mv`` の deny reason。secrets manager / .env.example 派生を推奨。

    ``.envrc`` family では後半の代替案だけ専用の固定文言
    (``_BASH_MOVE_SUGGESTION_FORMAT_ENVRC``) に差し替える (0.29.1)。文言は
    basename に依存しない (マージ前レビューで、生成コマンドの表面ごとに
    指摘が続くため固定文言に戻した)。前半 (secrets manager 推奨) は format に
    依らないので共通のまま。``is_envrc`` は呼出側 (``bash_deny`` 経由で
    ``bash_handler``) が判定して渡す — 判定関数を自前で呼ばない。
    """
    basename = _basename_of(operand)
    note = (
        f"Bash コマンド ({first_token}) で機密ファイル ({operand}) を"
        "コピー / 移動しようとしたため block しました。"
        "別パスへの複製は gitignore 範囲外への漏洩リスクがあります。"
    )
    lines: list[str] = [f"note: {note}"]
    lines.extend(_common_meta_lines(first_token, operand))
    format_clause = (
        _BASH_MOVE_SUGGESTION_FORMAT_ENVRC
        if is_envrc
        else _BASH_MOVE_SUGGESTION_FORMAT_DOTENV
    )
    lines.append(
        "suggestion: バックアップが目的なら 1Password CLI / pass / git-secret"
        " 等の secrets manager を推奨します。" + format_clause
    )
    return _join_with_exclude_hint(lines, basename, relpath=relpath)


# git の global option のうち値を **別トークン** で取るもの (subcommand 抽出時に
# 値を読み飛ばす)。``--git-dir=<path>`` のような ``=`` 結合形は ``-`` 始まりとして
# 単独で skip される。
_GIT_GLOBAL_VALUE_OPTS = frozenset({
    "-C", "-c", "--git-dir", "--work-tree", "--namespace", "--config-env",
})

# git subcommand のうち「閲覧」ではなく index / 作業ツリーへの **操作** (0.19.0)。これ以外 (show / diff / log / cat-file / blame / grep 等)
# は従来通り「commit / 差分の閲覧」文面。0.18.0 までは全 subcommand が閲覧文面
# だったため ``git rm .env`` / ``git add .env`` が「閲覧しようとした」と誤った
# 意図を返していた。
_GIT_OPERATE_SUBCOMMANDS = frozenset({
    "add", "rm", "mv", "restore", "checkout", "reset", "stash", "clean",
    "update-index", "apply", "commit",
})


def _git_subcommand_of(command: str, operand: str = "") -> str:
    """command 文字列から deny 対象の ``git`` subcommand を推定する (0.19.0)。

    複合コマンド (``cd app && git add .env``) でも動くよう、``git`` トークン
    ごとに後続 window (次の ``git`` トークンまで) を見て operand を含むものを
    優先し、無ければ最初の ``git`` を採る。global option (``-C dir`` /
    ``-c k=v`` / ``--git-dir=...``) は読み飛ばす。``bash_deny`` の signature を
    変えずに済ませるため ``command`` 全体から推定する (``read_partial`` の
    ``-n N`` 抽出と同じトレードオフ)。解決できなければ空文字列。
    """
    if not command:
        return ""
    try:
        tokens = shlex.split(command, comments=False, posix=True)
    except ValueError:
        tokens = command.split()
    first_sub = ""
    i = 0
    n = len(tokens)
    while i < n:
        if tokens[i] != "git":
            i += 1
            continue
        j = i + 1
        sub = ""
        while j < n:
            tok = tokens[j]
            if tok in _GIT_GLOBAL_VALUE_OPTS:
                j += 2
                continue
            if tok.startswith("-"):
                j += 1
                continue
            sub = tok
            break
        k = j + 1
        while k < n and tokens[k] != "git":
            k += 1
        if operand and any(
            tok == operand or tok.endswith("=" + operand) for tok in tokens[j:k]
        ):
            # ``--pathspec-from-file=.env`` のような値結合形の operand も window
            # 一致に含める (deny 判定は別経路で確定済み、ここは文面のみ)。
            return sub
        if not first_sub:
            first_sub = sub
        i = max(k, i + 1)
    return first_sub


def _git_operate_suggestion(sub: str, safe_basename: str) -> str:
    """操作系 subcommand ごとの代替案 (``suggestion:`` 行の本文)。"""
    if sub == "rm":
        return (
            f"`git rm --cached {safe_basename}` (subcommand 直書き・"
            "`--pathspec-from-file` 無し) は index からの除去のみで allow されます。"
            " 作業ツリーからも削除する `--cached` 無しの形は値を失う破壊操作、"
            " `--pathspec-from-file` は operand の中身を pathspec として読み echo"
            " するため block します。untrack 後は値を rotate してください。"
        )
    if sub in ("add", "commit", "update-index", "mv"):
        prefix = (
            "`git mv` で別名にしても履歴と index に値が残ります。"
            if sub == "mv"
            else ""
        )
        return (
            f"{prefix}機密ファイルを commit 対象に含めないでください。"
            f" `.gitignore` に {safe_basename} を追加し、既に tracked なら"
            f" `git rm --cached {safe_basename}` で untrack した上で値を"
            " rotate してください。"
        )
    return (
        f"作業ツリーの {safe_basename} を上書き / 削除する可能性がある操作です。"
        " 現在の値が失われてよいかユーザーに確認してください"
        " (バックアップが必要なら secrets manager 側へ)。tracked なら"
        f" `git rm --cached {safe_basename}` で untrack してから扱ってください。"
    )


def _bash_deny_history(
    *,
    first_token: str,
    operand: str,
    command: str,
    file_render: str,
    dotenv_info: dict | None,
    grep_keys: list[str] | None,
    render_status: str,
    resolved_base: str,
    relpath: str = "",
) -> str:
    """``git`` の deny reason。subcommand で文面を分ける (0.19.0)。

    - 閲覧 (``git show HEAD:.env`` / ``git diff .env`` / ``git log -p .env`` 等):
      tracked なら漏洩済みの可能性を提示し ``git rm --cached`` + rotate を推奨。
    - 操作 (``git add`` / ``git rm`` / ``git mv`` / ``git restore`` 等、
      ``_GIT_OPERATE_SUBCOMMANDS``): 「閲覧」ではなく index / 作業ツリーへの
      操作として説明し、allow される ``git rm --cached`` 形を案内する。
    """
    basename = _basename_of(operand)
    safe_basename = _sanitize_for_inline(basename) or basename
    sub = _git_subcommand_of(command, operand)
    lines: list[str] = []
    if sub in _GIT_OPERATE_SUBCOMMANDS:
        note = (
            f"git {sub} で機密ファイル ({operand}) を index / 作業ツリーに"
            "対して操作しようとしたため block しました。"
        )
        lines.append(f"note: {note}")
        lines.extend(_common_meta_lines(first_token, operand))
        lines.append(
            f"suggestion: {_git_operate_suggestion(sub, safe_basename)}"
        )
    else:
        note = (
            f"git 経由で機密ファイル ({operand}) の commit / 差分を"
            "閲覧しようとしたため block しました。"
        )
        lines.append(f"note: {note}")
        lines.extend(_common_meta_lines(first_token, operand))
        lines.append(
            f"suggestion: この {safe_basename} が tracked になっているなら、"
            "過去 commit に値が残っており既に漏洩済みの可能性があります。"
            f" `git rm --cached {safe_basename}` で untrack 後に値を rotate"
            " してください (この形は allow されます)。"
            " untracked なら別パスから誤って参照していないか確認してください。"
        )
    return _join_with_exclude_hint(lines, basename, relpath=relpath)


def _bash_deny_transfer(
    *,
    first_token: str,
    operand: str,
    command: str,
    file_render: str,
    dotenv_info: dict | None,
    grep_keys: list[str] | None,
    render_status: str,
    resolved_base: str,
    relpath: str = "",
) -> str:
    """``curl`` / ``wget`` / ``scp`` / ``rsync`` の deny reason。"""
    basename = _basename_of(operand)
    note = (
        f"Bash コマンド ({first_token}) で機密ファイル ({operand}) を"
        "転送しようとしたため block しました。"
        "ネット越し / リモートへの転送は漏洩リスクが大きく強く非推奨です。"
    )
    lines: list[str] = [f"note: {note}"]
    lines.extend(_common_meta_lines(first_token, operand))
    lines.append(
        "suggestion: 機密値はリモート転送せず、必要があれば受信側で"
        " secrets manager (1Password CLI / Vault / SOPS 等) に置く構成に"
        "してください。"
    )
    return _join_with_exclude_hint(lines, basename, relpath=relpath)


def _bash_deny_archive(
    *,
    first_token: str,
    operand: str,
    command: str,
    file_render: str,
    dotenv_info: dict | None,
    grep_keys: list[str] | None,
    render_status: str,
    resolved_base: str,
    relpath: str = "",
) -> str:
    """``tar`` / ``zip`` / ``gzip`` の deny reason。--exclude を推奨。"""
    basename = _basename_of(operand)
    safe_basename = _sanitize_for_inline(basename) or basename
    note = (
        f"Bash コマンド ({first_token}) で機密ファイル ({operand}) を"
        "アーカイブに含めようとしたため block しました。"
        "アーカイブ経由で値がそのまま転送 / 配布されるリスクがあります。"
    )
    lines: list[str] = [f"note: {note}"]
    lines.extend(_common_meta_lines(first_token, operand))
    lines.append(
        "suggestion: アーカイブから機密ファイルを除外してください。"
        f" tar なら `--exclude={safe_basename}`、zip なら `-x {safe_basename}`、"
        " gzip は単一ファイル圧縮なので別ファイルを対象にしてください。"
    )
    return _join_with_exclude_hint(lines, basename, relpath=relpath)


def _bash_deny_generic(
    *,
    first_token: str,
    operand: str,
    command: str,
    file_render: str,
    dotenv_info: dict | None,
    grep_keys: list[str] | None,
    render_status: str,
    resolved_base: str,
    relpath: str = "",
) -> str:
    """既知 category 外の deny reason (0.7.0〜0.9.0 の generic 相当に minimal info を追加)。"""
    basename = _basename_of(operand)
    note = (
        f"Bash コマンド ({first_token}) の operand ({operand}) が"
        "機密パターンに一致するため block しました。"
        "値が LLM コンテキストに露出する可能性があります。"
    )
    lines: list[str] = [f"note: {note}"]
    lines.extend(_common_meta_lines(first_token, operand))
    _append_minimal_info(lines, file_render, render_status, resolved_base)
    return _join_with_exclude_hint(lines, basename, relpath=relpath)


# 9 builder + generic を category キーで dispatch する table。
_BashDenyBuilder = Callable[..., str]
_BASH_DENY_BUILDERS: dict[str, _BashDenyBuilder] = {
    "read_full": _bash_deny_read_full,
    "read_partial": _bash_deny_read_partial,
    "search": _bash_deny_search,
    "mutate": _bash_deny_mutate,
    "load": _bash_deny_load,
    "move": _bash_deny_move,
    "history": _bash_deny_history,
    "transfer": _bash_deny_transfer,
    "archive": _bash_deny_archive,
    "generic": _bash_deny_generic,
}


def bash_deny(
    first_token: str,
    operand: str,
    *,
    command: str = "",
    file_render: str = "",
    dotenv_info: dict | None = None,
    grep_keys: list[str] | None = None,
    render_status: str = "",
    resolved_base: str = "",
    relpath: str = "",
    is_envrc: bool = False,
    is_direnv_literal: bool = False,
) -> str:
    """Bash 操作の deny reason を plain text で構築する (0.10.0 で category dispatch)。

    first_token のカテゴリで builder を切替え、コマンド意図に合った文言と
    Read 同等 minimal info / matched_pattern_keys を埋め込む。新規 keyword
    引数 ``command`` / ``file_render`` / ``dotenv_info`` / ``grep_keys`` /
    ``render_status`` を渡さない呼び出しでも動作する (旧 0.7.0〜0.9.0 互換、
    generic 相当の出力)。

    Args:
        first_token: 検出されたコマンドの第 1 トークン (例: ``cat``)。
        operand: 引っかかった operand。literal path か glob 含む path。
        command: ``envelope["tool_input"]["command"]`` の全体文字列。
            head / tail の ``-n N`` 抽出に使う。
        file_render: ``redaction.file_render.render_for_bash`` で生成した
            ``<DATA>`` 包装込みの minimal info 文字列。空なら埋め込まない。
        dotenv_info: ``redact_dotenv`` の戻り値 dict。dotenv 以外 / 失敗時 None。
            search builder で matched_pattern_keys 照合、read_partial で
            head/tail 切り出しに使用。
        grep_keys: ``extract_grep_keys`` で抽出した env-var 名候補リスト。
            grep 系以外では None。
        render_status: ``render_for_bash`` の 3 番目の戻り値 (失敗 kind)。
            ``file_render`` が空のとき ``minimal info: unavailable (<理由>)``
            の理由ラベルと next action の選択に使う。成功時は空文字。
        relpath: operand の project root 相対 path (0.24.0)。literal operand が
            root 配下に解決できたときだけ handler が渡し、除外案内を path 形
            (``!<relpath>``、1 ファイルだけ) にする。glob / VCS pathspec /
            root 外は空文字 (basename 形のみ案内)。
        is_envrc: operand の basename が ``.envrc`` **family** (``*.envrc``、
            大文字小文字問わず) か (0.29.1、マージ前レビューの指摘で family 判定に復元)。
            ``move`` (``_bash_deny_move``) / ``load`` (``_bash_deny_load``)
            category だけが使う。判定は ``engine.is_envrc_basename`` で
            呼出側 (``bash_handler``) が行い、結果だけをここに渡す —
            ``core.messages`` は redaction 層を import しない方針を保つ
            (edit_deny / edit_handler と同じ分担)。
        is_direnv_literal: operand の basename が **literal** ``.envrc`` か
            (マージ前レビューの指摘で新設)。``load`` category だけが使う — direnv が実際に
            自動発見・自動 load するのは literal ``.envrc`` のみなので、
            family (``is_envrc``) の中でもこのフラグが True のときだけ
            direnv hook 経由の自動読込を案内する。判定は
            ``engine.is_direnv_literal`` で呼出側が行う。
    """
    category = _category_for_first_token(first_token)
    builder = _BASH_DENY_BUILDERS[category]
    kwargs: dict[str, object] = dict(
        first_token=first_token,
        operand=operand,
        command=command,
        file_render=file_render,
        dotenv_info=dotenv_info,
        grep_keys=grep_keys,
        render_status=render_status,
        resolved_base=resolved_base,
        relpath=relpath,
    )
    if category in ("move", "load"):
        kwargs["is_envrc"] = is_envrc
    if category == "load":
        kwargs["is_direnv_literal"] = is_direnv_literal
    return builder(**kwargs)


# -- E6: Edit / Write の状況別 deny 文面 (0.20.0) --------------------------
#
# ``kind`` は書き込み先の最終要素の状態 (``core.safepath.classify`` の結果) を
# **文面の分岐**に使うためのもの。0.4.2 の ``edit_deny(kind=...)`` は
# ``<GUARDRAIL_DENY reason="...">`` 属性に載せる **機械可読 schema** の一部で、
# 後段 hook が存在せず overengineering だったため 0.7.0 で撤去した。本引数は
# その再導入ではなく、思想 2 (block 時は意図を汲んだメッセージを返す) 側の
# 拡張で、値は reason 文字列の分岐にのみ使われる。
EditDenyKind = Literal["new", "overwrite", "symlink", "special", "directory"]

# kind → ``note:`` 行の本文テンプレート (``tool_label`` / ``basename`` を埋める)。
# 全 kind が語彙ルールどおり「block しました」で終わること
# (``tests/test_messages.py::TestVocabularyConsistency`` が全 kind を fixate)。
_EDIT_DENY_NOTE: dict[str, str] = {
    "new": (
        "{tool_label}: 機密パターン一致のファイル ({basename}) を新規作成"
        "しようとしたため block しました (実値が LLM コンテキストと作業ツリーに"
        "残るのを防ぐため)。"
    ),
    # 「上書き」と書かないのは Edit と Write で書き換え方が違うため
    # (Edit = 対象を絞った置換 / Write = ファイル全体の置換)。両方に当てはまる
    # 「書き換え」にし、tool 差は ``_EDIT_OVERWRITE_TOOL_CLAUSE`` 側で言う。
    "overwrite": (
        "{tool_label}: 既存の機密ファイル ({basename}) を書き換えようとしたため "
        "block しました (意図しない値の破壊と機密流出を防ぐため)。"
    ),
    "symlink": (
        "{tool_label}: symlink 経由で機密パターン一致のファイル ({basename}) に"
        "書き込もうとしたため block しました (実体側のファイルが書き換わるため)。"
    ),
    "special": (
        "{tool_label}: 非通常ファイル (FIFO / socket / device) である "
        "{basename} への書き込みを block しました。"
    ),
    "directory": (
        "{tool_label}: {basename} はディレクトリです。パス指定の誤り "
        "(末尾要素の取り違え) の可能性があるため書き込みを block しました。"
    ),
}

# kind → ``suggestion:`` 行 (除外 hint の手前に置く状況別の代替案)。
# ``overwrite`` は dotenv かどうかで文面が変わるため別扱い
# (``_edit_kind_suggestion``)。``new`` は代替案が「同じキーで .env.example を
# 作る」= dotenv 前提なので ``suggestion_alt`` (new_keys 依存) 側に置き、
# ここには行を持たない。
_EDIT_DENY_SUGGESTION: dict[str, str] = {
    "symlink": (
        "symlink 先が意図した参照か確認してください。実体が複数プロジェクトで"
        "共有される場所にあるなら、コピーを作らず symlink を維持する運用を"
        "推奨します。"
    ),
    "special": (
        "FIFO / socket / device への書き込みは意図しない副作用を招きます。"
        "通常ファイルを対象にするか、パス指定の誤りが無いか確認してください。"
    ),
    "directory": (
        "書き込み先のパスが正しいか確認してください "
        "(意図したファイルの親ディレクトリを指定していないか等)。"
    ),
}

# ``overwrite`` の代替案は **tool 軸 × format 軸の 2 つ**を連結して作る。
# 手書きの文面を組み合わせ数だけ用意すると、片方の軸を足したときに漏れる。
#
# tool 軸: Edit と Write は書き換え方が違う。0.20.0 の初版は両方に
# 「ファイル全体の上書きは現在の値を失います」「全体の上書きではなく差分適用を」
# と書いていたが、**Edit は既に対象を絞った置換**なので事実と違い、かつ
# 「patch にしろ」という助言も的外れだった (PR #47 Codex P2)。
_EDIT_OVERWRITE_TOOL_CLAUSE: dict[str, str] = {
    "Write": (
        "Write はファイル全体を置き換えるため、現在の値はすべて失われます。"
    ),
    "Edit": (
        "Edit は対象を絞った置換なのでファイル全体は失われませんが、"
        "機密ファイルへの書き込みは block 固定です。"
    ),
}
# ``handle()`` の既定 ``tool_label="Edit/Write"`` のような tool 未確定の呼び出し用。
_EDIT_OVERWRITE_TOOL_CLAUSE_DEFAULT = (
    "既存の機密ファイルへの書き込みは block 固定です。"
)

# format 軸: 「既存値を保ったまま反映する方法」。tool には依存しない。
_EDIT_OVERWRITE_FORMAT_CLAUSE_DOTENV = (
    "既存値を保ったまま項目を足すなら、dotenv-cli の merge 機能で "
    "`.env.example` の差分だけを追記できます。"
)
_EDIT_OVERWRITE_FORMAT_CLAUSE_OTHER = (
    "既存値を保ったまま項目を足すなら、差分適用 (patch) での反映を"
    "検討してください。"
)
# .envrc family (``*.envrc``、direnv 用 shell script) は dotenv-cli merge /
# .env.example の対象ではない (テンプレート慣習は ``<basename>.example``) ため
# 専用の clause を持つ (0.29.0、engine.is_envrc_basename で判定。内部バックログ)。
#
# マージ前レビューの指摘 (P2、0.29.1): 初版は ".envrc は direnv の shell
# script です" の説明文を毎回埋め込んでいたため、この 3 clause (本関数 /
# ``_edit_suggestion_alt_new_envrc`` / ``_edit_suggestion_alt_default_envrc``)
# が既定文言 (.env 側の同役割の定数) より 36〜46 byte 長くなっていた。
# ``edit_deny`` は tail (この clause を含む) を先に組んでから残りを minimal
# info (上書き対象の既存キー一覧) の予算に回すため、固定文言が長いぶん同じ
# 条件でも .envrc の方が表示される鍵行が少なくなる回帰があった
# (レビュー指摘時の実測: n=15 で 13→11 行、n=30 で 10→7 行。本 fix 時の手元
# 再現 (鍵名 13 文字・値 20 文字の同一パディング) では n=15 で 15→13 行、
# n=30 で 10→8 行 — パディング差で絶対数は変わるが「.envrc の方が少ない」
# 傾向は同じ)。説明文を削り `<basename>.example` を直接案内する形にして、
# 既定文言比 +15 byte 以内に収めた (``_edit_suggestion_alt_update_envrc`` が
# 既にこの形 — ファイル名だけ差し替えている — なので同じパターンに揃えた)。
#
# マージ前レビューの指摘 (P2): 直前の 0.29.1 内 fix は文言を固定文字列
# (``.envrc.example``) にしていたため、``foo.envrc`` のような非 literal な
# family basename に対しても無関係な literal ``.envrc.example`` を案内して
# いた。テンプレート案内を実際の basename から動的に派生させる関数に変更する
# (``example = f"{basename}.example"``)。
# ``tests/test_messages.py::TestEnvrcClauseByteBudget`` /
# ``TestEnvrcOverwriteKeyLineParity`` が回帰を固定する。
def _edit_overwrite_format_clause_envrc(example: str) -> str:
    return (
        f"既存値を保ったまま項目を足すなら、`{example}` を用意し、"
        "値は direnv 側で与えてください。"
    )


# ``suggestion_alt:`` (new_keys があるときだけ出る) の kind 別文面。
_EDIT_SUGGESTION_ALT_NEW = (
    "同じキー名で `.env.example` を作成し、値は空にしてください。"
    "実値は手動入力か 1Password CLI 等のシークレット管理ツール経由で設定します。"
)
# .envrc family 版 (basename 派生、マージ前レビューの指摘)。説明文を削り既定文言比 +15 byte
# 以内に収めた経緯は ``_edit_overwrite_format_clause_envrc`` 直前のコメント参照。
def _edit_suggestion_alt_new_envrc(example: str) -> str:
    return (
        f"同じ変数名で `{example}` を作成し、値は空にしてください。"
        "実値は direnv 側や 1Password CLI 等のシークレット管理ツール経由で"
        "設定します。"
    )


_EDIT_SUGGESTION_ALT_DEFAULT = (
    "追加予定のキー名を `.env.example` に追記すると、"
    "差分把握がしやすくなります (値は後で個別設定)。"
)
# .envrc family 版 (basename 派生、マージ前レビューの指摘)。同上 (説明文を削り既定文言比
# +15 byte 以内に収めた)。
def _edit_suggestion_alt_default_envrc(example: str) -> str:
    return (
        f"追加予定の変数名を `{example}` に追記すると、"
        "差分把握がしやすくなります (値は後で個別設定)。"
    )


# overwrite かつ new_keys の全件が既存キー集合に含まれる (= 純粋な値の更新で
# 新規追加が無い) ときの suggestion_alt (0.26.0)。
#
# _EDIT_SUGGESTION_ALT_DEFAULT をそのまま使うと、上の ``suggested_keys:`` に
# 既存キー (例: 既存 TOKEN の値を差し替えただけ) が並んでいるのに
# 「追加予定のキー名」と説明する自己矛盾になる (同じ reason の minimal info
# セクションで「既存キーとして表示」しているのと矛盾)。suggested_keys の
# 2 セクション化はしない (変更範囲を最小にする判断、NOTES 参照) 代わりに、
# alt 側で **上の一覧が更新であって追加ではない**ことを明示的に言い直す。
#
# **長さは既定文言と同程度に保つ** (0.26.0 隔離内レビュー P2-1)。``edit_deny``
# は tail (この文言を含む) を先に組んでから残りを minimal info の予算に回す
# ため、ここが長いと minimal info セクションが丸ごと消える
# (``minimal info: unavailable`` すら出ない)。初版は 383 byte あり、corpus
# 1,623 件中 30 件で実際に消えていた。「値の更新はユーザーに直接依頼するか
# 1Password CLI 経由で」の一文は ``_EDIT_OVERWRITE_*_CLAUSE`` 側の
# suggestion と重複するので落とす。上限は
# ``tests/test_messages.py::TestEditSuggestionAltUpdateBudget`` が固定する。
_EDIT_SUGGESTION_ALT_UPDATE = (
    "上記の suggested_keys は新規追加ではなく **既存キーの値の更新**です"
    "（`.env.example` への追記は不要）。"
)
# .envrc family 版 (0.29.0、マージ前レビューの指摘で basename 派生化)。ファイル名を
# ``<basename>.example`` に差し替え、長さは既定文言とほぼ同じに保つ
# (上記の budget 制約と同じ理由)。
def _edit_suggestion_alt_update_envrc(example: str) -> str:
    return (
        "上記の suggested_keys は新規追加ではなく **既存キーの値の更新**です"
        f"（`{example}` への追記は不要）。"
    )


# 上書き対象の既存ファイルを Read 同等 minimal info として載せるときのラベル。
_EDIT_EXISTING_LABEL = "minimal info (Read 同等 / 上書き対象の既存ファイル):"

# minimal info を出せなかったときの理由ラベル。ラベル文言は Bash 側の
# ``_MINIMAL_INFO_UNAVAILABLE`` と意味が同じ status を共有する (実体は
# ``render_for_bash`` を再利用しているため)。next action だけは Edit 専用に
# する: Bash 側の「Read tool に **絶対パス** を渡す」は先行 cd で cwd が
# ずれる Bash 固有の事情が前提で、file_path が最初から絶対パスで確定している
# Edit/Write では的外れ。
#
# 0.26.0 より前は理由を問わず単一ラベル + 単一 next action
# (``_EDIT_EXISTING_NEXT_ACTION``) を返していたが、これは render 失敗時には
# 二重に事実と違った: (1) Read も ``ask_or_deny`` (非 bypass では ask) に
# 倒れるので verdict は "block" ではない、(2) render 失敗時の Read は同じ
# 理由で **1 行も** minimal info を返さない。budget 分岐
# (``_EDIT_EXISTING_UNAVAILABLE_BUDGET``、情報自体は取得できている) だけは
# Read 誘導が正しいので、次アクションを 2 系統に分ける。
_EDIT_EXISTING_UNAVAILABLE_RENDER = "既存ファイルの読み取り / 解析に失敗"
_EDIT_EXISTING_UNAVAILABLE_BUDGET = "reason の byte 予算に収まらないため省略"

# status 別の理由ラベル (0.26.0)。keys は ``redaction.file_render.render_for_bash``
# / ``core.messages._MINIMAL_INFO_UNAVAILABLE`` と同じ slug。未知 / 空文字は
# ``_EDIT_EXISTING_UNAVAILABLE_RENDER`` (旧来の汎用ラベル) にフォールバックする。
_EDIT_EXISTING_UNAVAILABLE_LABELS: dict[str, str] = {
    "unresolved": "既存ファイルが見つからない (削除 / 移動された可能性)",
    "not_regular": "通常ファイルではない (symlink / 特殊ファイル)",
    "stat_failed": "ファイル状態の確認に失敗した (権限 / IO)",
    "open_failed": "安全な open に失敗した (権限 / symlink 検知)",
    "redact_failed": "内容の解析に失敗した (想定外の形式)",
    "normalize_failed": "パスの正規化に失敗した",
}

_EDIT_EXISTING_NEXT_ACTION = (
    "既存のキー構成を確認したい場合は、同じ **絶対パス** を Read tool に"
    "渡してください (Read も block されますが同じ minimal info が返ります)。"
)
# render 失敗 (権限 / IO / 形式不明等) 時の next action。budget 分岐と違い、
# Read への切替を勧めない — 同じファイルを同じ理由で読むので情報は増えない。
_EDIT_EXISTING_RENDER_FAILED_ACTION = (
    "同じ絶対パスを Read tool で読んでも同じ理由で失敗し、情報は返りません。"
    "ファイルの権限・実体を確認してください。"
)

# ``redaction.engine.build_reason`` が組む ``<DATA>`` 包装の閉じタグと
# header 行数 (``<DATA ...>`` / ``NOTE: ...`` / ``file: ...``)。
_DATA_CLOSING_TAG = "</DATA>"
_DATA_HEADER_LINES = 3

# 固定 tail として守る末尾 ``note:`` 行の本数の上限 (0.31.0、内部バックログ)。
#
# 0.26.0 は「``</DATA>`` の直前 1 行」だけを固定 tail にしていた。
# ``redaction.engine.build_reason`` の ``extra_notes`` (truncation 注記 /
# デコード注記) は **body の後ろ**に並ぶため、注記が付く入力クラス
# (BOM 付き / UTF-16 / 32KB 超) では per-format の免責 note が最終行では
# なくなり、折り畳みで黙って落ちていた。連続する ``note:`` 行をまとめて守る。
#
# 上限 4 は現状の最大本数 = dotenv の 0 件開示 (``_UNPARSED_NOTE``) +
# per-format の免責 note + truncation 注記 + デコード注記。5 本目を足す変更を
# したら ``TestFitDataBlockMultipleTailNotes`` が落ちるので、そのとき上限も
# 一緒に見直す (黙って保護が外れないようにテストで固定してある)。
_MAX_TAIL_NOTES = 4


def _line_cost(line: str) -> int:
    """``"\\n".join`` に 1 行足したときの増分 byte 数 (改行 1 byte 込み)。"""
    return len(line.encode("utf-8")) + 1


# omit marker に付ける next action の英語文言 (0.26.0)。DATA block の
# 中身は英語で統一されている (``build_reason`` / ``format_dotenv`` 等) ため
# ここも英語にする。Read tool は「同じ絶対パスなら Bash/Edit より広い予算
# (exclude hint 等の固定行を持たない) で折り畳まれる」ため、Bash/Edit の
# 呼出元から見ると実際に情報が増える提案になる。Read 自身の呼出元
# (``fit_read_reason``) だけは渡さない — 自己参照 (Read の中で Read を
# 勧める) になり事実として無意味なため。
_OMIT_ACTION_USE_READ = "use Read tool with the absolute path for the rest"

# 省略マーカーの単位ラベル (0.26.0)。既定は「行」。keys-only scan のブロックは
# 1 行 = 1 鍵なので「鍵」と言い換える — ``... (2 more lines)`` では「鍵名を
# 何個落としたか」が読み手に伝わらないため。
_OMIT_UNIT_LINES = "lines"
_OMIT_UNIT_KEYS = "keys"

# ``redaction.keyonly_scan.KEYONLY_SCAN_MARKER`` と同じ文字列。``core`` から
# ``redaction`` を import すると依存が逆流する (``redaction.file_render`` が
# ``core.safepath`` を使っている) ため、実体は両側に置き
# ``tests/test_messages.py`` の assumption test で突合する。
_KEYONLY_SCAN_MARKER = "keys-only scan"

# ``<DATA>`` ブロック内で **明細行 (1 エントリ 1 行)** に使われるインデント。
# per-format の renderer (``format_dotenv`` / ``format_keyonly`` /
# ``format_jsonlike`` / ``_format_yaml`` / ``format_pem``) はすべて、エントリ
# 1 件を 2 space インデントの 1 行として出す規約になっている。見出し行
# (``format:`` / ``entries:`` / ``keys (in order):``) と末尾 ``note:`` は
# インデントしない。``_count_detail_lines`` はこの規約で明細行を数える
# (``tests/test_messages.py`` の assumption test が生成側と突合する)。
_DATA_DETAIL_INDENT = "  "

# 省略マーカーの固定 prefix。``_omit_marker`` の出力もこれで始まる (明細行と
# 同じインデントなので、明細行を数えるときは prefix で除外する)。
_OMIT_MARKER_PREFIX = f"{_DATA_DETAIL_INDENT}... ("


def _omit_marker(
    n: int, next_action: str = "", unit: str = _OMIT_UNIT_LINES
) -> str:
    suffix = f"; {next_action}" if next_action else ""
    return f"{_OMIT_MARKER_PREFIX}{n} more {unit}{suffix})"


def _count_detail_lines(lines: list[str]) -> int:
    """``<DATA>`` ブロックの行列から**明細行**の数を返す。

    明細行 = 見出し行 (``build_reason`` の header 3 行 + ``format:`` /
    ``entries:`` / ``keys (in order):`` 等) でも末尾 ``note:`` でも省略
    マーカーでもない、実際のエントリ 1 件を表す行。``_DATA_DETAIL_INDENT``
    の規約で判定する。

    header 3 行を index で読み飛ばす前提は ``_omit_unit_for`` の
    ``format:`` 行 sniff と同じ (``_DATA_HEADER_LINES``)。
    """
    return sum(
        1
        for line in lines[_DATA_HEADER_LINES:]
        if line.startswith(_DATA_DETAIL_INDENT)
        and not line.startswith(_OMIT_MARKER_PREFIX)
    )


def _omit_unit_for(block: str) -> str:
    """``<DATA>`` ブロックの ``format:`` 行から省略単位ラベルを決める。

    ``build_reason`` の header 3 行の直後が本文の 1 行目 (``format:``) である
    ことに依存する (``_DATA_HEADER_LINES`` と同じ前提。
    ``TestDataBlockAssumptions`` が生成側と突合している)。
    """
    for line in block.split("\n", _DATA_HEADER_LINES + 1)[
        : _DATA_HEADER_LINES + 1
    ]:
        if line.startswith("format:") and _KEYONLY_SCAN_MARKER in line:
            return _OMIT_UNIT_KEYS
    return _OMIT_UNIT_LINES


# per-format renderer が本文 2 行目に必ず置く総数の行 (``entries: N``)。
# ``format:`` 行の直後という位置も ``TestDataBlockAssumptions`` で生成側と
# 突合する。
_DATA_ENTRIES_PREFIX = "entries: "


def _entries_total(block: str) -> int | None:
    """``<DATA>`` ブロックの見出しから ``entries: N`` の総数を読む。

    省略マーカーに「実際に見えていない件数」を出すために使う (0.26.0 外部
    レビュー R1)。``format:`` 行の sniff (``_omit_unit_for``) と同じ header
    領域だけを見る — 明細行に ``entries:`` が現れることはないが、走査範囲を
    見出しに限れば将来 renderer が変わっても誤検出しない。

    Returns:
        読めた総数。行が無い / 整数でない場合は ``None`` (呼出側は従来の
        「落とした行数」に fallback する)。
    """
    for line in block.split("\n", _DATA_HEADER_LINES + 2)[
        : _DATA_HEADER_LINES + 2
    ]:
        if line.startswith(_DATA_ENTRIES_PREFIX):
            try:
                return int(line[len(_DATA_ENTRIES_PREFIX):].strip())
            except ValueError:
                return None
    return None


def _omit_count(omitted: int, kept: list[str], total: int | None) -> int:
    """省略マーカーに出す件数を決める。

    既定は ``omitted`` (= 落とした**行数**)。``total`` (``entries:``) を
    読めた場合は **総数 − 残した明細行数** = 「実際に見えていない件数」を出す。

    行数ベースが不足する理由 (0.26.0 外部レビュー R1): 折り畳みは preview
    上限 (``keyonly_scan.PREVIEW_CAP``) の **さらに内側**で効くため、
    「60 行の preview のうち 37 行を落とした」しか言えず、preview 段階で
    隠れた 440 件が数から消える (500 鍵で ``... (37 more keys)`` と出て
    477 件不可視を隠していた)。

    逆向きの誤りもある: ``omitted`` は明細行以外 (``scanned_bytes:`` /
    ``keys (...)`` 見出し / note 保護を外した 2 段目の ``note:``) も数えるので、
    きつい折り畳みでは鍵数を **過大**に言う (掃引実測: 5 鍵のファイルで
    ``entries: 5`` と ``... (9 more keys)`` が同居。最大 +4)。``total`` が
    読めるブロックでは ``entries:`` と明細行の対応が renderer 側で保証されて
    いる (``TestDataBlockAssumptions``) ので ``hidden`` が厳密解であり、
    過小にも過大にもならない。

    ``hidden <= 0`` は「総数より多くの明細行が残っている」= 前提が崩れた
    ブロックなので、従来値 (``omitted``) に戻す。0 を出して「隠れているものは
    無い」と言い切るより、行数ベースの概数のほうが安全側 (省略マーカー自体が
    「何かは落ちた」の signal であり、0 と併記すると矛盾する)。
    """
    if total is None:
        return omitted
    hidden = total - _count_detail_lines(kept)
    return hidden if hidden > 0 else omitted


def _fit_data_block(block: str, budget: int, next_action: str = "") -> list[str]:
    """``<DATA>`` 包装済み minimal info を ``budget`` byte 以内の行列に収める。

    先頭から行を採用し、入り切らない分は ``  ... (N more lines)`` に畳む。
    閉じタグ ``</DATA>`` は必ず残す (包装が壊れると ``escape_data_tag`` の
    外殻破壊防御が意味を失うため)。

    0.26.0 から、閉じタグの直前が per-format の ``note:`` 行 (「実値は
    無い」等の免責事項。``format_dotenv`` / ``format_jsonlike`` /
    ``format_opaque`` は全て末尾をこの規約で終える) なら、それも閉じタグと
    同格の固定 tail として保護を試みる。0.31.0 からは **連続する ``note:``
    行を ``_MAX_TAIL_NOTES`` 本までまとめて**守る (``build_reason`` の
    ``extra_notes`` が body の後ろに並ぶため、免責 note が最終行でない
    入力クラスがある)。ただし note を保護すると
    **明細行 (``_count_detail_lines``) が 0 行に後退する**場合は、
    **note を諦めて閉じタグだけを保護する従来動作にフォールバック**し、
    浮いた予算を明細行に回す。情報を今までより減らしてしまっては本末転倒
    なため、2 段構えにしている。

    フォールバックの判定は「1 行も採用できないか」ではなく
    **「明細行が 0 になるか」**である。``<DATA>`` ブロックには header 3 行と
    ``format:`` / ``entries:`` の見出しが常に入るので、前者の条件では
    「見出しと省略マーカーだけで中身ゼロ」の状態を検出できない
    (0.26.0 の初版はこの取り違えで、Edit / Write の minimal info で
    0.25.0 なら見えていた key 行が 0 行に落ちていた)。

    保護を外しても明細行が増えないブロック (明細行を持ちえない
    ``(no entries)`` / ``(no keys matched)`` / JSON の root が配列やスカラー、
    など) では note 保護つきの結果を返す — 得るものが無いのに免責事項だけ
    落とすのは純損失なため。閉じタグと省略マーカーはどちらの段でも残る。

    省略マーカーの件数は、``entries:`` を読める keys-only ブロックでは
    **総数 − 残した明細行数** (``_omit_count``)。折り畳みは preview 上限
    (``keyonly_scan.PREVIEW_CAP``) の内側で効くので、落とした**行数**では
    preview 段階で隠れた分を数え落とす (0.26.0 外部レビュー R1)。

    Args:
        block: ``redaction.file_render.render_for_bash`` の 1 番目の戻り値。
        budget: この block に使ってよい byte 数 (各行の改行 1 byte を含む)。
        next_action: 省略マーカーに付ける追加の action (``_omit_marker`` 参照)。
            空文字なら付けない。

    Returns:
        採用した行のリスト。1 行も採用できなければ空リスト。
    """
    unit = _omit_unit_for(block)
    # 総数は keys-only のときだけ使う (省略マーカーの単位が「鍵」= 明細行と
    # 1:1 対応する形のときにしか「総数 − 残した明細行数」が意味を持たない。
    # dotenv 等は preview 上限が無いので落とした行数と一致する)。
    total = _entries_total(block) if unit == _OMIT_UNIT_KEYS else None
    fitted = _fit_data_block_core(
        block, budget, protect_note=True, next_action=next_action, unit=unit,
        total=total,
    )
    if _count_detail_lines(fitted):
        return fitted
    relaxed = _fit_data_block_core(
        block, budget, protect_note=False, next_action=next_action, unit=unit,
        total=total,
    )
    if _count_detail_lines(relaxed) > _count_detail_lines(fitted):
        return relaxed
    return fitted if fitted else relaxed


def _fit_data_block_core(
    block: str,
    budget: int,
    *,
    protect_note: bool,
    next_action: str = "",
    unit: str = _OMIT_UNIT_LINES,
    total: int | None = None,
) -> list[str]:
    """``_fit_data_block`` の実装本体 (note 保護の有無を切替可能にしたもの)。

    ``total`` は ``entries:`` の総数 (``_entries_total``)。渡すと省略マーカーの
    件数が「総数 − 残した明細行数」になる (``_omit_count``)。
    """
    lines = block.split("\n")
    closing: list[str] = []
    body = lines
    if lines and lines[-1] == _DATA_CLOSING_TAG:
        closing = [lines[-1]]
        body = lines[:-1]
        if protect_note:
            # 末尾 note は 1 本とは限らない (0.31.0)。``build_reason`` の
            # ``extra_notes`` が body の後ろに並ぶため、per-format の免責 note が
            # 最終行でなくなる入力クラスがある (``_MAX_TAIL_NOTES`` の注記)。
            while (
                len(closing) <= _MAX_TAIL_NOTES
                and body
                and body[-1].startswith("note:")
            ):
                closing = [body[-1]] + closing
                body = body[:-1]
    closing_cost = sum(_line_cost(x) for x in closing)
    # 省略マーカーの幅は件数の桁数で変わる。まず「落とした行数」の上限
    # (``len(body)``) で予約し、実際に出す件数がその予約に収まらなければ
    # 予約を広げて畳み直す。``total`` (最大 ``keyonly_scan.MAX_KEYS``) で
    # 常に予約すると桁が増えたぶん (例: 67 → 500 で +1 byte) だけ、収まって
    # いたはずの明細行を 1 行落とす — 掃引実測で 183 点。
    # 停止性: 予約 cost は毎周 **狭義単調増加**し、件数は
    # ``max(len(body), total)`` に有界なので必ず止まる (実測は最大 2 周)。
    marker_reserve = _line_cost(_omit_marker(len(body), next_action, unit))
    while True:
        kept: list[str] = []
        used = 0
        for i, line in enumerate(body):
            cost = _line_cost(line)
            has_rest = i < len(body) - 1
            need = cost + closing_cost + (marker_reserve if has_rest else 0)
            if used + need > budget:
                break
            used += cost
            kept.append(line)

        if len(kept) <= _DATA_HEADER_LINES:
            return []
        omitted = len(body) - len(kept)
        if not omitted:
            return kept + closing
        marker = _omit_marker(_omit_count(omitted, kept, total), next_action, unit)
        if _line_cost(marker) <= marker_reserve:
            kept.append(marker)
            return kept + closing
        marker_reserve = _line_cost(marker)


def _edit_kind_suggestion(
    kind: str,
    is_dotenv: bool,
    tool_label: str,
    is_envrc: bool = False,
    basename: str = "",
) -> str:
    """kind 別 ``suggestion:`` 行の本文を返す (無ければ空文字)。

    ``overwrite`` だけ **tool 軸 × format 軸**の連結。それ以外の kind は tool に
    依存しない (新規作成 / symlink / 特殊ファイルの事情は Edit と Write で同じ)。

    format 軸は dotenv / envrc / other の 3 値 (0.29.0)。``is_envrc`` は
    ``is_dotenv`` が True のときだけ意味を持つ (``.envrc`` は
    ``_detect_format`` 上 dotenv 系に含まれるため、is_dotenv=False かつ
    is_envrc=True にはならない)。``is_envrc`` は family 全体 (``*.envrc``、
    大文字小文字問わず) を指す (マージ前レビューの指摘)。``basename`` はテンプレート案内
    (``<basename>.example``) を動的に組み立てるために使う — ``is_envrc``
    が True のときだけ参照する。
    """
    if kind != "overwrite":
        return _EDIT_DENY_SUGGESTION.get(kind, "")
    tool_clause = _EDIT_OVERWRITE_TOOL_CLAUSE.get(
        tool_label, _EDIT_OVERWRITE_TOOL_CLAUSE_DEFAULT
    )
    if is_envrc:
        format_clause = _edit_overwrite_format_clause_envrc(f"{basename}.example")
    elif is_dotenv:
        format_clause = _EDIT_OVERWRITE_FORMAT_CLAUSE_DOTENV
    else:
        format_clause = _EDIT_OVERWRITE_FORMAT_CLAUSE_OTHER
    return f"{tool_clause}{format_clause}"


def _edit_existing_info_lines(
    existing_render: str,
    budget: int,
    status: str = "",
) -> list[str]:
    """``overwrite`` の minimal info セクションを予算内で組む。

    予算に収まらないときは **黙って省略せず** ``minimal info: unavailable``
    + next action の 2 行に降りる (0.16.0 の silent degradation 対策と同じ方針)。
    その 2 行すら入らない場合だけセクション全体を落とす — 末尾の除外案内
    (``suggestion: ... patterns.local.txt ...``) を残す方を優先するため。

    ``status`` (0.26.0): ``existing_render`` が空 (= render 失敗) の
    ときだけ効く。``handlers.edit_handler._render_existing`` が転送する
    ``render_for_bash`` の失敗 kind で、理由ラベルを status 別にし、
    next action を「render 失敗」と「budget 超過 (情報自体は取得できている)」の
    2 系統に分ける。旧実装は理由を問わず単一ラベル + Read 誘導の next action
    だった (render 失敗時は Read も同じ理由で必ず失敗するため誤誘導だった)。
    """
    if existing_render:
        fitted = _fit_data_block(
            existing_render, budget - _line_cost(_EDIT_EXISTING_LABEL),
            next_action=_OMIT_ACTION_USE_READ,
        )
        if fitted:
            return [_EDIT_EXISTING_LABEL] + fitted
        fallback = [
            f"minimal info: unavailable ({_EDIT_EXISTING_UNAVAILABLE_BUDGET})",
            f"suggestion: {_EDIT_EXISTING_NEXT_ACTION}",
        ]
    else:
        label = _EDIT_EXISTING_UNAVAILABLE_LABELS.get(
            status, _EDIT_EXISTING_UNAVAILABLE_RENDER
        )
        fallback = [
            f"minimal info: unavailable ({label})",
            f"suggestion: {_EDIT_EXISTING_RENDER_FAILED_ACTION}",
        ]

    if sum(_line_cost(x) for x in fallback) > budget:
        return []
    return fallback


def edit_deny(
    tool_label: str,
    basename: str,
    new_keys: list[str] | None = None,
    extra_note: str = "",
    *,
    kind: EditDenyKind,
    is_dotenv: bool = False,
    is_envrc: bool = False,
    existing_render: str = "",
    existing_render_status: str = "",
    existing_keys: frozenset[str] = frozenset(),
    max_suggested_keys: int = 30,
    relpath: str = "",
) -> str:
    """Edit / Write の deny reason を plain text で構築する (0.20.0 で kind 分岐)。

    行の並びは Bash 側 builder と揃える —
    ``note:`` → ``basename:`` → minimal info → ``suggested_keys:`` →
    ``extra_note:`` → 状況別 ``suggestion:`` → 除外案内 ``suggestion:``。

    ### 予算 (``core.output.MAX_REASON_BYTES``) の扱い

    minimal info セクション以外を先に組んでから残り byte を計算し、その範囲に
    収まる行数だけ minimal info を載せる。したがって **この関数が minimal info
    を足したせいで末尾の除外案内が truncate されることはない**
    (``suggested_keys`` だけで予算を使い切る極端な入力では、E6 以前と同様に
    ``core.output._truncate`` が最終防御として働く)。

    ### 文面を決める軸は 2 つ (kind と tool)

    ``kind`` (書き込み先の状態) と ``tool_label`` (Edit か Write か) は **直交**
    する。``overwrite`` の代替案だけが両方に依存し、tool 軸の clause と format
    軸の clause を連結して作る (``_edit_kind_suggestion``)。Edit は対象を絞った
    置換、Write はファイル全体の置換なので、同じ ``overwrite`` でも
    「現在の値がすべて失われる」かどうかが変わるため。

    Args:
        tool_label: ``Edit`` / ``Write`` のラベル。``overwrite`` の代替案の
            tool 軸 clause の選択にも使う (未知の値は tool 中立の clause)。
        basename: 書き込み先ファイルの basename。``basename:`` 行と除外 hint で
            ``!<basename>`` に展開される。
        new_keys: dotenv parse で抽出された新規キー名リスト (順序維持)。
            非 dotenv では空リストか None を渡す。``overwrite`` かつ全件が
            ``existing_keys`` に含まれる場合は「更新」文面に切り替わる
            (0.26.0)。
        extra_note: ``extra_note:`` 行に入れる補足。kind で表現しきれない文脈を
            呼出側が足すための拡張点 (0.20.0 時点で handler は使わない)。
        kind: 書き込み先の状態 (``new`` / ``overwrite`` / ``symlink`` /
            ``special`` / ``directory``)。文面の分岐にのみ使い、判定
            (deny/ask/allow) には影響しない。**必須キーワード** —
            既定値を置くと呼び忘れたときに「新規作成です」と誤った説明を
            返してしまうため。
        is_dotenv: 対象 basename が dotenv 系か。``overwrite`` の代替案を
            dotenv-cli merge にするかの判定に使う。
        is_envrc: 対象 basename が ``.envrc`` **family** (``*.envrc``、大文字
            小文字問わず) か (0.29.0、マージ前レビューの指摘で family 判定に復元)。
            ``is_dotenv`` (``.envrc`` は dotenv 系に含まれる) と直交ではなく
            **その特化**: True のときは dotenv-cli merge / `.env.example`
            系の助言の代わりに、``basename`` から動的に組み立てた
            `<basename>.example` / direnv 前提の助言を返す
            (``engine.is_envrc_basename`` 参照)。
        existing_render: ``kind == "overwrite"`` のとき、上書き対象の既存
            ファイルを ``redaction.file_render.render_for_bash`` に通した
            ``<DATA>`` 包装文字列。空なら unavailable 行に降りる。
        existing_render_status: ``existing_render`` が空のときの失敗理由
            (``render_for_bash`` の status slug、0.26.0)。unavailable
            行の理由ラベルと next action を status 別に分岐するために使う。
            ``existing_render`` が非空なら無視される。
        existing_keys: ``kind == "overwrite"`` のとき、上書き対象ファイルの
            既存キー名集合 (dotenv のみ、0.26.0)。``new_keys`` の
            **全件**がこの集合に含まれる場合、``suggested_keys`` は新規追加
            ではなく値の更新だと分かるので ``suggestion_alt`` の文面を
            切り替える。取得できない (非 dotenv / render 失敗) ときは空集合を
            渡す — 判定できないので従来の「追加予定」文面のままにする
            (誤って「更新」と言い切らない安全側)。
        max_suggested_keys: ``new_keys`` の上限 (3KB 制約のため切り詰める)。
        relpath: 書き込み先の project root 相対 path (0.24.0)。root 配下に
            解決できたときだけ handler が渡し、除外案内を path 形
            (``!<relpath>``、1 ファイルだけ) にする。空なら basename 形のみ。
    """
    note = _EDIT_DENY_NOTE[kind].format(
        tool_label=tool_label, basename=basename
    )

    head: list[str] = [f"note: {note}", f"basename: {basename}"]
    tail: list[str] = []

    if new_keys:
        shown = new_keys[:max_suggested_keys]
        remaining = len(new_keys) - len(shown)
        tail.append("suggested_keys:")
        for k in shown:
            tail.append(f"  {k}=")
        if remaining > 0:
            tail.append(f"  ... ({remaining} more)")
        envrc_example = f"{basename}.example"
        if kind == "new":
            alt = (
                _edit_suggestion_alt_new_envrc(envrc_example)
                if is_envrc
                else _EDIT_SUGGESTION_ALT_NEW
            )
        elif (
            kind == "overwrite"
            and existing_keys
            and set(new_keys) <= existing_keys
        ):
            # 全件が既存キー = 純粋な値の更新で新規追加が無い。
            # 部分一致 (新規キーと既存キーが混在) は「追加予定」側の説明が
            # 少なくとも新規分には正しいままなので、従来文面を維持する。
            alt = (
                _edit_suggestion_alt_update_envrc(envrc_example)
                if is_envrc
                else _EDIT_SUGGESTION_ALT_UPDATE
            )
        else:
            alt = (
                _edit_suggestion_alt_default_envrc(envrc_example)
                if is_envrc
                else _EDIT_SUGGESTION_ALT_DEFAULT
            )
        tail.append(f"suggestion_alt: {alt}")

    if extra_note:
        tail.append(f"extra_note: {extra_note}")

    kind_suggestion = _edit_kind_suggestion(
        kind, is_dotenv, tool_label, is_envrc, basename
    )
    if kind_suggestion:
        tail.append(f"suggestion: {kind_suggestion}")

    # 除外案内は ``_join_with_exclude_hint`` が最後に付ける (Bash 経路と同じ)。
    #
    # 0.23.0 の初版は tail に直接 append していたが、``suggested_keys`` が
    # 予算計算に入っていなかったため、書き込む content にキーが多いと
    # **レシピ (`!.env`) だけ見えて警告と「承認なしに追加しない」が切れる**
    # 状態になっていた (実測: 57 文字級のキー 30 本で発生)。
    # 可変長側 (suggested_keys / existing info) を削って案内の場所を確保する。
    hint_len = len(
        f"\nsuggestion: {_exclude_hint(basename, True, relpath)}".encode("utf-8")
    )

    info: list[str] = []
    if kind == "overwrite":
        used = len("\n".join(head + tail).encode("utf-8")) + hint_len
        info = _edit_existing_info_lines(
            existing_render, MAX_REASON_BYTES - used, existing_render_status,
        )

    return _join_with_exclude_hint(
        head + info + tail, basename, literal_name=True, relpath=relpath
    )


# -- M3: patterns.txt 読込失敗 --------------------------------------------

PolicySeverity = Literal["deny", "pause"]


def policy_unavailable(severity: PolicySeverity, tool_label: str = "") -> str:
    """``patterns.txt`` が読めない時の reason を返す (M3, 0.7.0 で plain text 化)。

    severity:
      - ``"deny"``: Bash handler 用 (全 mode block)。
      - ``"pause"``: Read / Edit / Write 用 (ask_or_deny で安全側)。

    tool_label が空でなければ pause 文の prefix として埋める。deny 系では
    無視 (Hook 自体の問題のため)。
    """
    if severity == "deny":
        return (
            "ガードポリシー (patterns.txt) が読み込めないため "
            "Bash コマンドを block しました。"
            "plugin パッケージング / 設定を確認してください。"
        )
    prefix = f"{tool_label}: " if tool_label else ""
    return (
        f"{prefix}ガードポリシー (patterns.txt) が読み込めません。"
        "plugin パッケージング / 設定を確認してから再試行してください。"
    )


# -- M2: Read handler 用 ask_or_deny --------------------------------------

ReadAskKind = Literal[
    "symlink",
    "special",
    "directory",
    "io_error",
    "normalize_failed",
    "redaction_failed",
    "open_failed",
]


def read_ask(kind: ReadAskKind) -> str:
    """Read tool で発生した判定不能ケースの reason 文 (ask_or_deny 用, M2)。

    末尾は「~してから再試行してください」で揃え、LLM が次にとれる action を
    明示する。
    """
    if kind == "symlink":
        return (
            "symlink 経由で機密パターンに一致するファイルを読もうとしています。"
            "symlink 先が意図した参照か確認してから再試行してください。"
        )
    if kind == "special":
        return (
            "非通常ファイル (FIFO / socket / device) が機密パターンに一致します。"
            "意図的な参照か確認してから再試行してください。"
        )
    if kind == "directory":
        return (
            "指定された path はディレクトリです。パス指定の誤り "
            "(末尾要素の取り違え) の可能性があるため確認してから"
            "再試行してください。"
        )
    if kind == "io_error":
        return (
            "ファイル状態の確認に失敗しました (権限 / IO エラー)。"
            "権限と存在を確認してから再試行してください。"
        )
    if kind == "normalize_failed":
        return (
            "file_path の正規化に失敗しました。"
            "パス文字列の異常 (NUL バイト等) を確認してから再試行してください。"
        )
    if kind == "redaction_failed":
        return (
            "redaction 処理に失敗しました。"
            "ファイル形式が想定外の可能性があります。手動で内容を確認してください。"
        )
    if kind == "open_failed":
        return (
            "安全な open に失敗しました (symlink race / 非通常ファイル疑い)。"
            "ファイル状態を確認してから再試行してください。"
        )
    # type-check ガードで到達しないが、念のためのフォールバック
    return "判定不能のため確認のため一時停止します。"  # pragma: no cover


# -- `.npmrc` 内容ゲートの deny 根拠 (0.34.0) ------------------------------

# prefix に並べるキー名の上限と、1 件あたりの表示長。**固定長にすること** —
# `fit_read_reason` の予算計算 (`read_handler`) が prefix 分を引いて折り畳む
# ため、ここが可変長だと minimal info 側の折り畳み量が読めなくなる。
_NPMRC_KEYS_LIMIT = 5
_NPMRC_KEY_MAXLEN = 48
# prefix 全体の byte 上限。キー名が多バイト文字だけで埋まっていても、
# minimal info 側の折り畳み予算をここ以上に食わない。
_NPMRC_PREFIX_MAX_BYTES = 512


def npmrc_auth_prefix(count: int, keys: list[str]) -> str:
    """``.npmrc`` を内容ゲートが block したときの根拠 1 行 (0.34.0)。

    0.34.0 で ``.npmrc`` の deny は「認証設定行が実際にある」という精密な
    信号になったが、既存の minimal info は ini の keys-only scan なので
    ``//registry…/:_authToken`` のような**認証キーを 1 件も拾わない**
    (``redaction.keyonly_scan._KEY_RE`` の対象外)。結果として deny reason に
    無害な設定キーだけが並び、「壊れたファイルを block した」ようにも
    「除外レシピを足せば解決する」ようにも読めてしまう (= 保護を切る方向の
    ナッジ)。block の根拠そのものを先頭に 1 行で出す。

    **値は載せない** — ``_shared.npmrc.scan_auth_lines`` はキー名しか返さない。
    キー名も ``_NPMRC_KEY_MAXLEN`` で切り、``_NPMRC_KEYS_LIMIT`` 件までに
    絞って全体を固定長に収める。

    認証行が 0 件のとき (decode 不能 / サイズ上限超などの fail-closed 経路)
    は**空文字列**を返す — 見つけていない根拠を書かないため。
    """
    if count <= 0:
        return ""
    tail = "値は読んでいません。この行が 1 行も無ければ allow になります。\n"
    shown = [
        _sanitize_for_inline(k)[:_NPMRC_KEY_MAXLEN] for k in keys[:_NPMRC_KEYS_LIMIT]
    ]
    listed = ", ".join(shown) if shown else "(取得できず)"
    rest = len(keys) - len(shown)
    if rest > 0:
        listed += f" ほか {rest} 件"
    prefix = f"note: .npmrc に認証設定行 {count} 件 (キー名: {listed})。{tail}"
    if len(prefix.encode("utf-8")) > _NPMRC_PREFIX_MAX_BYTES:
        # キー名が異常に長い / 多バイトの場合は件数だけに落とす (上限を
        # 超えた prefix が minimal info の折り畳み予算を食わないように)。
        return f"note: .npmrc に認証設定行 {count} 件。{tail}"
    return prefix


# -- Grep handler 用 deny (0.34.0) ----------------------------------------

GrepDenyKind = Literal["path", "glob"]


def grep_deny(kind: GrepDenyKind, target: str, relpath: str = "") -> str:
    """Grep tool の deny reason (0.34.0、内部バックログ)。

    ``kind``:
      - ``"path"``: ``tool_input.path`` が機密パターンに一致するファイル
      - ``"glob"``: ``tool_input.glob`` が機密名に一致する (literal または
        dotenv stem に展開されうる glob)

    Read の deny と違って **minimal info は出さない** — Grep は判定時点で
    ファイルを開いていないため (path 判定は lstat のみ)、鍵名を出すには
    Read と同じ読込を丸ごと足すことになる。値も鍵名も載せず、Read へ
    誘導する方が reason としても短く済む。``target`` は、``glob`` なら
    Claude Code が ripgrep に渡す片のうち当たったもの (0.36.9、
    ``handlers.grep_handler._split_like_cli``。片では当たらず文字列全体で当たった
    ときは書いたまま。除外の片だけで当たり、除外の片を除いても当たるときは除いた形
    (0.36.12。``!`` で始まらないので、除外の案内が ``!!`` を勧めない))、``path`` なら Grep が検索するパスに展開した後の形
    (0.36.8、``core.safepath.expand_like_cli``。basename は既に露出している
    前提 — README「設計上のトレードオフ」)。
    """
    basename = _basename_of(target)
    if kind == "glob":
        note = (
            f"Grep の glob ({target}) が機密パターンに一致するファイルに"
            "展開されうるため block しました。"
            "一致行がそのまま検索結果として返るため、値の一部が"
            "コンテキストに露出します。"
        )
        suggestion = (
            "suggestion: 検索対象を機密ファイル以外に絞ってください"
            " (glob を具体化する / path でディレクトリを指定する)。"
            "機密ファイルの中身が必要なら Read ツールで開いてください"
            " (値は伏せられ、鍵名だけの要約が返ります)。"
        )
    else:
        note = (
            f"Grep の検索対象 ({target}) が機密パターンに一致するため"
            " block しました。"
            "一致行がそのまま検索結果として返るため、値の一部が"
            "コンテキストに露出します。"
        )
        suggestion = (
            "suggestion: 鍵の有無を確かめたいだけなら Read ツールで開いて"
            "ください (値は伏せられ、鍵名だけの要約が返ります)。"
            "別のファイルを検索したい場合は path を修正してください。"
        )
    lines = [f"note: {note}", f"matched_target: {target}", suggestion]
    return _join_with_exclude_hint(lines, basename, relpath=relpath)


def grep_pause(glob: str) -> str:
    """Grep の ``glob`` が静的に判定できないときの reason (0.34.0、``ask_or_allow``)。

    Bash operand の ``bash_lenient("glob_uncertain")`` と**同じ三態・同じ
    末尾フレーズ**にする (判定を揃えた以上、文面も揃える)。``glob`` 文字列
    そのものは既に露出しているので埋めてよい (``grep_deny`` と同じ前提)。
    """
    head = (
        f"Grep の glob ({_sanitize_for_inline(glob)}) にワイルドカード "
        "(`*` / `?` / `[` / `{`) が含まれており、機密パターンと交差しうるため"
        "静的に判定できません。検索対象を具体化するか確認してください。"
    )
    return f"{head} {_BASH_LENIENT_SUFFIX}"


# -- H2 + M2: Edit/Write 用 ask_or_deny -----------------------------------

EditPauseKind = Literal[
    "normalize_failed",
    "io_error",
    "parent_not_directory",
]


def edit_pause(kind: EditPauseKind, tool_label: str = "Edit/Write") -> str:
    """Edit / Write で判定不能ケースの reason 文 (ask_or_deny 用)。"""
    if kind == "normalize_failed":
        return (
            f"{tool_label}: file_path の正規化に失敗しました。"
            "パス文字列を確認してから再試行してください。"
        )
    if kind == "io_error":
        return (
            f"{tool_label}: ファイル状態の確認に失敗しました (権限 / IO)。"
            "ファイル権限と存在を確認してから再試行してください。"
        )
    if kind == "parent_not_directory":
        return (
            f"{tool_label}: 親ディレクトリが通常ディレクトリではありません "
            "(symlink / 特殊 / 不在)。親ディレクトリの状態を確認してから "
            "再試行してください。"
        )
    return f"{tool_label}: 判定不能のため一時停止します。"  # pragma: no cover


# -- H2: Bash 用 ask_or_allow ---------------------------------------------

BashLenientKind = Literal[
    "hard_stop",
    "opaque_prefix",
    "residual_metachar",
    "shell_keyword",
    "tokenize_failed",
    "segment_too_large",
    "normalize_failed",
    "program_dynamic",
    "glob_uncertain",
]

# autonomous モードに関する固定 suffix。permission_mode が auto / bypass の
# 場合は実際の判定で allow に倒すが、reason 文上では「LLM がどう振る舞うべきか」
# だけを伝える。
_BASH_LENIENT_SUFFIX = (
    "判定不能のため確認を挟みます (auto / bypass では通過)。"
)


def bash_lenient(kind: BashLenientKind, detail: str = "") -> str:
    """Bash の静的解析不能ケースを ask_or_allow で扱う際の reason 文。

    Args:
        kind: 解析不能の種別
        detail: ``shell_keyword`` の場合のキーワード名など追加情報
    """
    if kind == "hard_stop":
        head = (
            "Bash コマンドに動的展開 / heredoc / process 置換 / 入力リダイレクト "
            "/ グループ化 ($, バッククォート, $(...), <<, <(...), <, (), {}) が"
            "含まれています。"
        )
    elif kind == "opaque_prefix":
        head = (
            "Bash コマンドが静的解析対象外の wrapper / インタプリタ / 任意 path "
            "実行で始まっています。"
        )
    elif kind == "glob_uncertain":
        head = (
            "Bash コマンドの operand に glob (`*` / `?` / `[` 等) が含まれており、"
            "機密パターンと交差しうるため静的に判定できません。"
            "リテラル path に書き換えるか確認してください。"
        )
    elif kind == "segment_too_large":
        head = (
            "Bash セグメントが静的解析の長さ上限を超えています "
            "(巨大な引数やペイロードを 1 コマンドに埋め込んだ形)。"
        )
    elif kind == "residual_metachar":
        head = (
            "Bash セグメント内に解析対象外のリダイレクト / metachar が"
            "残っています。"
        )
    elif kind == "shell_keyword":
        kw = detail or "?"
        head = (
            f"シェル予約語 / 制御構文 ({kw}) で始まるセグメントは"
            "静的解析対象外です。"
        )
    elif kind == "tokenize_failed":
        head = "Bash コマンドの tokenize に失敗しました。"
    elif kind == "normalize_failed":
        head = "Bash コマンド内のパス正規化に失敗しました。"
    elif kind == "program_dynamic":
        what = detail or "?"
        head = (
            f"プログラム / 設定文字列にコマンド実行 / ファイル入出力の構文 "
            f"({what}) が含まれています (awk・sed のプログラム、git の shell alias "
            "等)。シングルクォートは Bash の展開を止めるだけで、呼び出される"
            "プログラムには解釈されます。"
        )
    else:  # pragma: no cover — kind は Literal で型保護
        head = "Bash コマンドの静的解析に失敗しました。"
    return f"{head} {_BASH_LENIENT_SUFFIX}"


# -- __main__ wrapper 用 (起動 / 入力 / 内部例外) -------------------------


def hook_invocation_error() -> str:
    """argparse 失敗時の reason 文。LLM ではなく settings.json を直すべき類。"""
    return (
        "redact-hook の起動引数が不正です。"
        "settings.json の hooks 定義 (--tool 引数) を確認してください。"
    )


def stdin_parse_failed() -> str:
    """stdin の JSON 解析失敗時の reason 文。"""
    return (
        "hook 入力 JSON の解析に失敗しました。"
        "Claude Code 側 hook envelope 不整合の可能性があります。"
    )


def stdin_empty() -> str:
    """stdin が 0 byte だったときの reason 文 (0.32.0、内部バックログ)。

    ``stdin_parse_failed`` と文面を分けるのは、この状態が「壊れた JSON が
    来た」ではなく「**envelope が 1 byte も来なかった**」= hook の起動経路
    そのものの異常で、ユーザーが取るべき確認が違うため (hook 定義 / ラッパ
    スクリプト / stdin のリダイレクト)。
    """
    return (
        "hook 入力 (stdin) が空でした。envelope が読めないと対象ファイルも"
        "permission mode も判定できないため block しました。"
        "hook の起動経路 (hooks.json の command、ラッパスクリプト、stdin の"
        "リダイレクト) を確認してください。"
    )


# 0.34.0 (内部バックログ): ``unsupported_platform()`` を撤去した。
# ``__main__`` 冒頭の「SIGALRM 非対応なら全 tool 呼出を deny」ゲートと対で
# 存在していた文面で、ゲート撤去により唯一の呼出元が消えたため。Windows は
# 「未検証」であって「無条件 deny」ではなくなった (README の「対応 OS」節)。


def handler_internal_error(tool: str, exc_type: str = "") -> str:
    """handler 内部例外 catch-all の reason 文 (ask_or_deny 用)。"""
    suffix = f" ({exc_type})" if exc_type else ""
    return (
        f"{tool} handler 内部エラー{suffix}で安全側に倒しました。"
        "操作を変えて再試行するか、~/.claude/logs/redact-hook.log を"
        "確認してください。"
    )
