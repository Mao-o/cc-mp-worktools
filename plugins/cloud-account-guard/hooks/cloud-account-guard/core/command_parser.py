"""Bash コマンド文字列を検証対象候補セグメントに分解するユーティリティ。

- split_on_operators: `&&` / `||` / `;` / `|` / `|&` / 単独の `&` / `\\n` で分割。
  quote / $() / ${} / バッククォート内は保護 (subshell 内の quote も追跡)。
  `2>&1` / `>&` / `&>` は区切りではない。区切りの演算子も要るときは
  split_with_separators
  heredoc (`<<EOF` 〜 `EOF`) の本文は 1 セグメントに取り込んで分割しない。
  bash コメント (unquoted `#` 以降行末まで) は無視
- strip_leading_env: 先頭の `FOO=bar` 形式環境変数割当を剥がす
- strip_transparent_wrappers: 透過的 wrapper (`sudo`, `time`, `nohup`,
  `env`, `command`, `builtin`, `exec`, `npx`, `timeout`, `nice`, `stdbuf`,
  `setsid`, `caffeinate`, `watch`, `xargs`, `pnpm exec`, `pnpm dlx`, `pnpx`,
  `yarn dlx`, `npm exec`, `yarn exec`, `mise exec [TOOL@VERSION...] --`, `mise x ... --`,
  `bun x`, `bunx`、CLI 名の前の `pnpm` / `yarn`) とその直後のフラグ
  (`sudo -u USER` 等) を剥がす
- extract_candidates: 上記に加えてシェル構文プレフィックス (`(` / `{` /
  `!` / `if`〜`do` 等の予約語 / 先頭リダイレクト)、末尾の `)` `;` `}` `&`、
  コマンド名のパス・`\\` エスケープを正規化し、「コマンドマッチにかける候補
  断片」と、その断片の先頭に書かれていたインライン環境変数
  (`AWS_PROFILE=prod` 等) の dict を返す。検証 subprocess に同じ env を渡して
  コマンド実行時と同条件でアカウント検証するため (剥がすだけで使わない非対称を解消)

参考: liberzon/claude-hooks の smart_approve.py のアプローチをベースに独自実装。
"""
from __future__ import annotations

import contextlib
import os
import re
import shlex

_WRAPPERS_SINGLE = {
    "sudo", "time", "nohup", "command", "builtin", "exec", "npx",
    # v0.9.0 追加。いずれも「後続コマンドを継承 env のまま起動する」実行ラッパで、
    # 剥がさないと mutating コマンド (`timeout 30 gh pr create` 等) が
    # service に match せず検証をすり抜けていた。
    "timeout", "nice", "stdbuf", "setsid", "caffeinate", "watch", "xargs",
}
# 2 語・3 語の wrapper は語を落とすだけで、flag は読まない (option 付きは剥がさない。後ろが
# `-` で始まる語になり、どの CLI にも一致しない)。v0.32.0 で `yarn dlx` / `npm exec` /
# `npm exec --` を、v0.33.0 で `yarn exec` を足した。起動の根拠 (docs / 実測) は docs/wrapper-env-audit.md の D16 表。
_WRAPPERS_TWO = {
    ("pnpm", "exec"), ("pnpm", "dlx"), ("bun", "x"), ("yarn", "dlx"), ("npm", "exec"), ("yarn", "exec"),
}
_WRAPPERS_THREE = {("npm", "exec", "--")}
# `--` の無い `npm exec` は、後ろの `-` で始まる語を npm が自分の option として読み、CLI に渡さない
# (npm 11: `npm exec firebase deploy --project p` の firebase は `deploy p` を受け取る)。CLI が受け取る
# 引数を決められないので、後ろに `-` で始まる語があれば剥がさない (`--` の後ろは npm が読まない)。
# `yarn exec` (v0.33.0) も同じく剥がさない。yarn 1 は CLI 名の後ろの `-` で始まる語 (`--project p` は次の語も) を
# 自分の option として読んで CLI に渡さず、`--` も落とす。yarn 2〜4 はどれもそのまま渡す (`yarn exec firebase deploy
# --project p` の firebase は、yarn 1.22 で `deploy`、yarn 2.4 / 3.8 / 4.9 で `deploy --project p` を受け取る)。
# `yarn exec -- <CLI>` はどの版も `--` の後ろをそのまま渡す (実測) が、`--` を含む形は一律に候補にしないので、
# この集合の判定で剥がさない。
_WRAPPERS_TAKE_LATER_OPTIONS = {("npm", "exec"), ("yarn", "exec")}
# 上の集合のうち、語の頭の引用符・`\`・`$` を外してから `-` を探す wrapper (v0.33.0)。シェルは `'-P'` /
# `"--project"` / `\-P` / `$'-P'` を `-P` / `--project` にして渡すので、yarn 1 はこれも自分の option として読む
# (yarn 1.22 で実測)。空白で分けた語で見るので、引用符の中の空白の後ろ (`"a -b"`) でも剥がさないが、`yarn exec`
# は 0.32.2 まで剥がしていなかったので、検証から外れる形は増えない。`npm exec` は 0.32.0 の判定 (空白で分けた語の
# 頭が `-`) のまま。
_WRAPPERS_TAKE_LATER_QUOTED_OPTIONS = {("yarn", "exec")}
_LEADING_QUOTING = "'\"\\$"
# CLI 名の位置に `=` を含む語 (`AWS_PROFILE=prod`) があれば剥がさない wrapper (v0.33.0)。`yarn exec AWS_PROFILE=prod
# aws ...` は、どの版も aws を起動しない (yarn 1 / 2 は `AWS_PROFILE=prod` という名前の CLI を探して止まり、yarn 3 / 4
# は代入だけを実行して終わる。実測)。剥がすと hook は aws を代入の値で照合し、シェル経由の wrapper の中
# (`watch 'yarn exec AWS_PROFILE=prod aws ... && aws ...'`) では後ろの段の aws にも代入の値を継いで、起動時の値で
# 照合しなくなる。
_WRAPPERS_NAME_WITHOUT_ASSIGNMENT = {("yarn", "exec")}
# 1 語の別名 (v0.32.0)。`bunx` = `bun x`、`pnpx` = `pnpm dlx`。別名の元と同じく語を落とすだけ。
_WRAPPERS_ALIAS = {"bunx", "pnpx"}
# 後ろに使う tool の指定 (`node@20` / `aws-cli@2` / `python`。0 個以上) を並べてから `--` で
# コマンドを始める wrapper (v0.32.0。0.31.2 までは tool の指定の無い `mise exec --` だけ)。
# `--` の前に `-` で始まる語 (option) があるか、`--` が無ければ剥がさない。
_WRAPPERS_TOOL_ARGS = {("mise", "exec"), ("mise", "x")}
# `pnpm <名前>` / `yarn <名前>` (v0.32.0)。名前が下の CLI 名と一致するときだけ剥がす。pnpm / yarn は
# 同じ名前の package.json の script があればそちらを走らせる (CLI 名と区別できない) ので、名前の一致に絞る。
_BIN_RUNNERS = {"pnpm", "yarn"}
# CLI 名の後ろに `--` があると、引数を書き換えて CLI に渡す bin runner。yarn 1 は `--` より前の語を自分の
# option として読み、`--` を落として残りを渡す (yarn 1.22 で実測: `yarn firebase deploy -- --project p` の
# firebase は `deploy --project p`、`yarn firebase deploy --project p -- x` は `deploy x` を受け取る)。hook は
# `--` の後ろの option を読まず、前の option は CLI に届くと読むので、照合先を取り違える。後ろに `--` の語
# (引用符で包んだ `'--'` も同じ) があれば剥がさない。pnpm (8〜11 で実測) は `--` も前の語もそのまま渡す。
_BIN_RUNNERS_REWRITE_DOUBLE_DASH = {"yarn"}
# services/ の CLI 名と、検証の対象外の CLI (`core/unverified.py` の `UNVERIFIED_CLIS`)。一致は
# tests/test_package_runner_wrappers.py が確かめる (service を足したら、ここにも足す)。
_BIN_RUNNER_NAMES = frozenset({"gh", "firebase", "aws", "gcloud", "kubectl", "wrangler", "cf"})

# --- 透過 wrapper の env 伝播クラス分類 (D16) ---
#
# 各透過 wrapper を「pre-wrapper のインライン env が後続コマンドの実行環境に
# **実際に届くか**」で分類する。届くもの (passthrough) は剥がして env を収集・
# 伝播してよい。届かないもの (conditional_scrub) は誤った env を検証に渡すと
# 「検証 env ≠ 実行 env」の非対称 (= 未承認 profile での false-allow) になるため、
# 個別の補正ロジックが要る。
#
# この dict は **コードの振る舞いそのものではなく分類の宣言**。実際の剥がし/
# 収集は `_strip_one_wrapper` / `_normalize_segment` / `_sudo_preserves_env`
# が行う。dict の役割は (1) 将来 wrapper を `_WRAPPERS_*` に追加する人へ
# 「env 挙動を必ず分類せよ」と促す checklist、(2) テストが
# 「`_WRAPPERS_*` の全要素がこの dict のキーに存在する」ことを assert して
# 未分類 wrapper の混入を検出する guard、の 2 つ。分類の根拠と将来 wrapper
# 追加時のチェックリストは `docs/wrapper-env-audit.md` (D16) を正本とする。
#
# クラス:
#   "passthrough" — 継承 env を素通しする。pre-wrapper env を収集・伝播してよい
#                   (time / nohup / command / exec / npx / pnpm exec /
#                    mise exec -- / bun x / bunx / npm exec / pnpm <CLI 名> など)。
#                    `command` は外部 CLI を起動する場合も
#                    env を素通すので passthrough。`builtin` は外部 CLI 自体を
#                    起動しない (= service が match しない) ため env 伝播の有無は
#                    無害だが、分類上は素通し側に置く。
#   "conditional_scrub" — 既定では継承 env を scrub するが、フラグ次第で保持する。
#                    pre-wrapper env を無条件には伝播できない。現状 `sudo` のみ
#                    (`-E` / `--preserve-env[=LIST]` があれば保持、無ければ scrub)。
#                    `_sudo_preserves_env` が判定し、scrub 時は pre-sudo env を破棄する。
#
# **`env` は意図的にここに含めない**。`env` は `_strip_one_wrapper` で特別扱い
# され、オプション無し (`env FOO=bar cmd`) のときだけ剥がす。`env -i` (環境リセット)
# / `env -u NAME` (個別 unset) / `env --` は剥がさず opaque のまま残す
# (= セグメントが service に match せず検証もスキップ = 安全側)。env のリセット系を
# wrapper として剥がしてしまうと「実行は空/縮小環境 / 検証は親環境」の非対称に
# なるため、剥がさないことが正しい。詳細は D16 ノートの「env の扱い」節参照。
_WRAPPER_ENV_CLASS = {
    "sudo": "conditional_scrub",
    "time": "passthrough",
    "nohup": "passthrough",
    "command": "passthrough",
    "builtin": "passthrough",
    "exec": "passthrough",
    "npx": "passthrough",
    # v0.9.0 追加分。いずれも「継承 env をそのまま子プロセスへ渡す」実行ラッパ。
    # `timeout` / `xargs` / `stdbuf` / `setsid` は docs/wrapper-env-audit.md の
    # 「特に注意が要る将来 wrapper」表で env 継承として整理済み。`nice` /
    # `caffeinate` はローカル man page (nice(1) / caffeinate(8)) が
    # 「utility を実行する」ラッパであることを明記しており env をフィルタしない。
    # `watch` はコマンドを `sh -c` 経由で繰り返し起動するだけで env は継承する。
    "timeout": "passthrough",
    "nice": "passthrough",
    "stdbuf": "passthrough",
    "setsid": "passthrough",
    "caffeinate": "passthrough",
    "watch": "passthrough",
    "xargs": "passthrough",
    ("pnpm", "exec"): "passthrough",
    ("pnpm", "dlx"): "passthrough",
    ("bun", "x"): "passthrough",
    # v0.32.0 追加分。前置きの env が後ろの CLI に届くことを実測した (docs/wrapper-env-audit.md の D16 表)。
    # `mise exec` は 0.31.2 までの `("mise", "exec", "--")` (tool の指定の無い形) を含む。
    ("mise", "exec"): "passthrough",
    ("mise", "x"): "passthrough",
    ("yarn", "dlx"): "passthrough",
    ("npm", "exec"): "passthrough",
    ("npm", "exec", "--"): "passthrough",
    # v0.33.0。yarn 1.22 / 2.4 / 3.8 / 4.9 で前置きの env が後ろの CLI に届くことを実測した (yarn 4 は
    # project の `.env.yarn` の値を上に重ねる。README の守らない範囲)
    ("yarn", "exec"): "passthrough",
    "bunx": "passthrough",
    "pnpx": "passthrough",
    # `pnpm <CLI 名>` / `yarn <CLI 名>`
    "pnpm": "passthrough",
    "yarn": "passthrough",
}

# wrapper ごとの flag 分類。**3 分類**を厳密に区別する (PR #48 Codex P1 x2 の教訓):
#
#   1. 値を取らない       — 次の token を消費しない
#   2. 必須引数を取る     — 分離形 (`-u deploy`) でも `=` 形でも値を取る
#                          → `_WRAPPER_FLAGS_WITH_VALUE`
#   3. optional 引数を取る — GNU の long option 規約により **`=` 形でのみ**値を取る。
#                          bare 形 (`--replace`) は次の token を消費しない
#                          → `_WRAPPER_FLAGS_OPTIONAL_VALUE`
#
# 3 を 2 として登録すると `xargs --replace gh pr close {}` が `pr close {}` に
# 正規化され、実際には実行される `gh` が**検証をすり抜ける**。逆に 2 を 1 として
# 扱うと値 token でループが止まり、やはりコマンドを見失う。**どちらの取り違えも
# 「検証が消える」方向に倒れる**ため、分類は一次情報 (man page / --help) で確定させ、
# 根拠を docs/wrapper-env-audit.md に記録すること。
#
# 短縮の連結形 (`stdbuf -oL` / `xargs -I{}` / `xargs -i{}` / `timeout -k10`) は
# 「値を含む 1 トークン」としてそのまま消費されるため、登録は**分離形が正当な
# flag だけ**でよい。同様に long の `--key=value` 形は登録の有無に関わらず
# 1 トークンで消費される。
#
# 出所の凡例:
#   [local]  開発機にインストール済みの man page を逐語確認
#   [ref]    上流の公式リファレンス記述のみ (開発機に man page が無い)
_WRAPPER_FLAGS_WITH_VALUE = {
    # [local] sudo(8): `-C num` `-D directory` `-g group` `-h host` `-p prompt`
    # `-R directory` `-T timeout` `-u user` `-U user`。`-a`/`-r`/`-t` は Linux 版の
    # auth type / SELinux role / type (macOS の synopsis には無い)。
    "sudo": {
        "-u", "-g", "-U", "-p", "-C", "-D", "-h", "-r", "-t", "-T", "-R", "-a",
        "--user", "--group", "--other-user", "--prompt", "--close-from",
        "--chdir", "--host", "--role", "--type", "--command-timeout",
        "--chroot", "--auth-type",
    },
    # [local] time(1): `time [-al] [-h | -p] [-o file] utility`。`-f/--format` は GNU 版。
    "time": {"-o", "-f", "--output", "--format"},
    # [ref] npx: `-p, --package <spec>` / `-c, --call <cmd>` ほか。開発機に npx が
    # 無く man も無い。**v0.8.0 から存在するエントリ**なので削除すると
    # `npx -p pkg firebase deploy` の検証が新たに失われるため据え置く。
    # [local 実機] `npx --help` 逐語: `[--package <package-spec> ...]`
    # `[-c|--call <call>]` `[-w|--workspace <workspace-name> ...]`。
    # いずれも**非数値**なので登録必須。`--node-options` / `--node-arg` は
    # v0.8.0 から存在するエントリなので据え置く。
    # npm のグローバル option (`--registry` 等) は開集合で列挙不能 — 未登録のものは
    # 値が非数値なら検証が消えうる (報告に開示)。
    "npx": {
        "-p", "--package", "-c", "--call", "-w", "--workspace",
        "--node-options", "--node-arg",
    },
    # [local] `man 1 bash`: `exec [-cl] [-a name] [command [arguments]]`。
    "exec": {"-a"},
    # [ref] GNU coreutils timeout(1): `-s, --signal=SIGNAL` / `-k, --kill-after=DURATION`。
    # SIGNAL は数値とは限らない (`KILL`) ため登録が要る。DURATION は下の
    # arg-like ネットでも拾えるが、明示しておく。
    "timeout": {"-s", "--signal", "-k", "--kill-after"},
    # [local] nice(1): `nice [-n increment] utility`。GNU の長形式も同義。
    # 値は数値なので arg-like ネットでも拾えるが、一次情報があるので明示する。
    "nice": {"-n", "--adjustment"},
    # [local] stdbuf(1): `stdbuf [-e bufdef] [-i bufdef] [-o bufdef] [command]`。
    # bufdef は `L` / `B` など**非数値**を取りうるので登録が必須。
    "stdbuf": {"-i", "-o", "-e", "--input", "--output", "--error"},
    # [local] caffeinate(8): `caffeinate [-disu] [-t timeout] [-w pid] [utility ...]`。
    "caffeinate": {"-t", "-w"},
    # xargs は GNU / BSD の**全 option を列挙して分類済み** (docs の表を参照)。
    # [local] xargs(1) (BSD/macOS): `-E -I -J -L -n -P -R -S -s`
    # [ref] GNU findutils + GNU `xargs --help` 逐語 (外部レビュー環境で確認):
    #   `-a, --arg-file=FILE` / `-d, --delimiter=CHARACTER` /
    #   `--process-slot-var=VAR` はいずれも**必須引数かつ非数値**。
    #   非数値は下の arg-like ネットが効かないので登録が必須
    #   (登録漏れだと `xargs -a input gh pr close 1` の `gh` を見失い検証が消える)。
    # 数値を取る長形式 (`--max-args` / `--max-procs` / `--max-chars`) も
    # 分離形が正当なので明示する (ネットでも拾えるが二重の保険)。
    "xargs": {
        "-E", "-I", "-J", "-L", "-n", "-P", "-R", "-S", "-s", "-a", "-d",
        "--arg-file", "--delimiter", "--process-slot-var",
        "--max-args", "--max-procs", "--max-chars",
    },
    # `watch` は開発機に man page が無く一次情報を取れない。値を取る option
    # (`-n/--interval` / `-q/--equexit` 等) の値は**すべて数値**なので、
    # 表を空にしたうえで下の arg-like ネットに任せる。こうすると
    # 「その flag が値を取るか」の推測が不要になり、`watch -q 5 gh pr create` の
    # ように bool か値付きか判らない形でも正しくコマンドに到達できる。
    "watch": set(),
    # setsid(1) (util-linux) は `-c/--ctty` `-f/--fork` `-w/--wait` のみで
    # 値を取る flag が無い (= 既定の bool 扱いで足りる)。
}

# **`=` 形でのみ**値を取る flag (GNU の optional argument 規約)。bare 形は
# 次の token を消費してはいけない。
# [ref] GNU findutils xargs: `--replace[=R]` / `--eof[=eof-str]` /
# `--max-lines[=max-lines]`。短縮の `-i[R]` / `-l[N]` は引っ付け形でのみ値を取るので
# bool 扱い (連結形は 1 トークンで消費される) で正しく、ここには載せない。
_WRAPPER_FLAGS_OPTIONAL_VALUE = {
    "xargs": {"--replace", "--eof", "--max-lines"},
}

# 「表示して終了する」終端 option。これが付いた wrapper は**後続コマンドを実行しない**
# ため、剥がしてはいけない (剥がすと `watch --help gh pr create` が `gh pr create` に
# なり、実行されないコマンドで誤 deny する = 離脱要因そのもの)。
#
# 実機確認 (開発機にインストール済みのものを `--help` / `--version` で実行):
#   nice(1)   : `nice: -help: invalid nice value` (BSD。エラー終了し utility を実行しない)
#   stdbuf(1) : `illegal option -- -` + usage (同上)
#   xargs(1)  : `unrecognized option '--help'` + usage (同上)
#   npx       : help を表示して終了
#   sudo(8)   : man に `-h, --help` / `-V, --version` (第 1 synopsis 形が終端形)
# GNU 版は「help を表示して終了」、BSD 版は「不正 option でエラー終了」と挙動は違うが、
# **どちらも後続コマンドを実行しない**点は同じ。timeout / watch / setsid は開発機に
# 無く実機確認できないが、同じ POSIX/GNU 慣行に従う (報告に明記)。
#
# 短縮形 (`-h` / `-v` / `-V`) は**既定では終端扱いしない**。`sudo -h host` のように
# 値を取る別 option と衝突し、終端と誤判定すると検証が消えるため (過剰検証側に倒す)。
# 曖昧さの無い `sudo -V` だけ個別に登録する。
_TERMINATING_FLAGS = frozenset({"--help", "--version"})
_WRAPPER_EXTRA_TERMINATING = {
    "sudo": frozenset({"-V"}),
}


# wrapper が引数列を **シェル経由 (`sh -c "..."`) で実行するか、直接 exec するか**。
# シェル経由の場合、引数はクォートされた**コマンド文字列**として渡されることがあり、
# クォートを剥がして中身を解析しないと `watch 'gh pr create'` が
# `'gh pr create'` のまま残り、行頭 anchored な PATTERNS に一致せず検証が消える。
#
#   "shell_trailing" — flag の後ろの残り全体がシェルコマンド文字列
#   "shell_flag"     — 特定 flag が付いているときだけ上記になる
#   "shell_value"    — 特定 flag の**値**がシェルコマンド文字列
#   (未掲載の wrapper はすべて直接 exec = `utility [argument ...]` 形)
#
# 根拠:
#   watch : [ref] procps-ng `watch --help` の `-x, --exec` が
#           「pass command to exec instead of 'sh -c'」= **既定は sh -c 経由**
#   sudo  : [local man] sudo(8) `-s, --shell` /「If a command is specified, it is
#           passed to the shell for execution via the shell's -c option」。
#           `-i, --login` も同様
#   npx   : [local 実機] `npx --help` の usage 行 `npm exec -c '<cmd> [args...]'`
#           = `-c/--call` の値がシェルコマンド文字列
_WRAPPER_SHELL_EXEC = {
    "watch": ("shell_trailing", frozenset({"--exec", "-x"})),
    "sudo": ("shell_flag", frozenset({"-s", "--shell", "-i", "--login"})),
    "npx": ("shell_value", frozenset({"-c", "--call"})),
}


# 「コマンド名ではありえない」引数トークン: 純粋な数値 (+ 任意の時間単位)。
# 未登録の値付き flag があっても、その値が数値ならここで読み飛ばしてコマンド本体に
# 到達できる。実行可能ファイル名が純粋な数値になることは実質無いので、読み飛ばしが
# コマンドを食う心配がない。**flag 表の取り違えに対する構造的な安全網**であり、
# これがあるおかげで `watch` のように一次情報を取れない wrapper の表を空にできる。
_ARG_LIKE_RE = re.compile(r"^[0-9]+(?:\.[0-9]+)?[smhd]?$")


# --- 算術評価 `(( ... ))` の検出 (**この 1 箇所が唯一の判定**) ---------------
#
# `((` の意味を複数の経路がそれぞれ推測すると必ず食い違う。実際 v0.9.0 開発中に
# `split_on_operators` は算術として保護しているのに `_strip_leading_syntax` は
# ただの括弧として剥がしており、`(( gh ))` が `gh` に正規化されて**実行されない
# コマンドで誤 deny**していた。算術かどうかの判断は必ずこの関数を通すこと。
def _arithmetic_span(text: str, i: int) -> int | None:
    """`text[i:]` が算術評価 `(( ... ))` で始まるなら、その**直後**の index を返す。

    算術でない (= `((` で始まらない) か、閉じ `))` が現れないまま尽きるなら None。
    閉じない `((` を算術扱いすると残り全部を飲み込んでしまうため、
    **閉じているものだけ**を算術と認める (未終端 heredoc と同じ規律)。
    `$(( ... ))` は `$(` の subshell 追跡側で保護されるのでここでは扱わない。
    """
    n = len(text)
    if i + 1 >= n or text[i] != "(" or text[i + 1] != "(":
        return None
    depth = 2
    j = i + 2
    while j < n:
        ch = text[j]
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
            if depth == 0:
                return j + 1
        j += 1
    return None


# --- ANSI-C quoting `$'...'` の展開 ------------------------------------------
#
# `man 1 bash` QUOTING 節の逐語表 (bash 3.2 / 5.x の両方を確認):
#   \a alert / \b backspace / \e \E escape / \f form feed / \n newline /
#   \r carriage return / \t tab / \v vertical tab / \\ backslash /
#   \' single quote / \" double quote / \? question mark /
#   \nnn 8 進 (1-3 桁) / \xHH 16 進 (1-2 桁) /
#   \uHHHH (1-4 桁) / \UHHHHHHHH (1-8 桁) / \cx control-x
#
# 展開せずに literal のまま delimiter にすると、`<<$'E\x4fF'` の terminator
# (実際は `EOF`) を見つけられず、**後続コマンドを本文として飲み込む** = 検証が消える。
_ANSI_C_SIMPLE = {
    "a": "\a", "b": "\b", "e": "\x1b", "E": "\x1b", "f": "\f", "n": "\n",
    "r": "\r", "t": "\t", "v": "\v", "\\": "\\", "'": "'", '"': '"', "?": "?",
}


def _expand_ansi_c(text: str) -> str | None:
    """`$'...'` の中身を展開する。解釈できないエスケープがあれば None。

    None を返した場合、呼び出し側は **heredoc と見なさない** (本文行が候補になる
    = 過剰検証側)。誤って別の delimiter に解決して本文を飲み込むより安全。
    """
    out: list[str] = []
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        if ch != "\\":
            out.append(ch)
            i += 1
            continue
        if i + 1 >= n:
            return None  # 末尾の孤立した backslash は解釈不能
        nxt = text[i + 1]
        if nxt in _ANSI_C_SIMPLE:
            out.append(_ANSI_C_SIMPLE[nxt])
            i += 2
            continue
        if nxt in "01234567":
            j = i + 1
            while j < n and j < i + 4 and text[j] in "01234567":
                j += 1
            out.append(chr(int(text[i + 1:j], 8) & 0xFF))
            i = j
            continue
        if nxt in "xuU":
            limit = {"x": 2, "u": 4, "U": 8}[nxt]
            j = i + 2
            while j < n and j < i + 2 + limit and text[j] in "0123456789abcdefABCDEF":
                j += 1
            if j == i + 2:
                return None  # 桁が無い (`\x` 単独) は解釈不能
            value = int(text[i + 2:j], 16)
            out.append(chr(value & 0xFF) if nxt == "x" else chr(value))
            i = j
            continue
        if nxt == "c":
            if i + 2 >= n:
                return None
            out.append(chr(ord(text[i + 2].upper()) ^ 0x40))
            i += 3
            continue
        return None  # 未知のエスケープ
    return "".join(out)


# `${` から閉じ `}` を探す範囲の上限 (文字数)。範囲内で閉じないものは「閉じていない」扱い
# (= 1 領域にしない = 中の演算子で切る側。検証が消える側ではない)。
_PARAM_EXPANSION_SCAN_LIMIT = 4096

# `${` と `$(` の入れ子 (相互再帰) の深さの上限。これより深い `${` は「閉じていない」扱い
# (`${x:-$(echo ${x:-$(echo ...` が数百段あっても再帰の上限に当たらない)。深さには `$(` の
# 入れ子も数える (`$(` が 64 段より深い位置の `${` も閉じていない扱い)。`$(` そのものは深さに
# 関係なく閉じ `)` まで辿る。
_DOLLAR_NEST_LIMIT = 64


class _DollarMemo:
    """`$(` / `${` の終端の memo (同じ text の同じ位置を 2 度走査しない)。

    `${` が閉じないと、呼び出し側はその中身を 1 文字ずつ読み直し、中の `$(` をもう一度走査する。
    memo が無いと入れ子 1 段ごとに走査が倍になり、`${x:-$(echo ` の繰り返し 40 段で
    事実上止まる。text が変わったら捨てる。深さの上限で「閉じていない」とした結果も memo に
    残るので、終端は厳密には text と位置だけでは決まらない: 深い位置で上限に当たった `${` を
    浅い位置から引き直すと、閉じていない扱いのまま返る。トップレベルでは分割が増える側だが、
    `$(` の中では、閉じない扱いの `${` の中の `(` / `)` を `$(` が数えるので、`$(` の閉じる位置が
    ずれて検証が減る側に倒れうる (入れ子が 64 段近いときだけ。0.28.0 は `${` を常に 1 文字ずつ
    読んでいたので、それより悪くはならない)。

    `brace` は走査中のパラメータ展開 `${...}` の段数 (その中の `$(` では comment を読まない)。
    """

    __slots__ = ("text", "ends", "depth", "brace")

    def __init__(self) -> None:
        self.text: str | None = None
        self.ends: dict[int, int | None] = {}
        self.depth = 0
        self.brace = 0


_DOLLAR_MEMO = _DollarMemo()
_UNSET = object()


def _ansi_c_quote_end(text: str, i: int, limit: int | None = None) -> int | None:
    r"""`text[i:]` の `$'` から始まる ANSI-C 引用符の閉じ `'` の直後の index。`limit` までに閉じなければ None。

    中の `\` は次の 1 文字と組で飛ばす (`\'` と `\\` は引用符を閉じない)。bash 3.2 / zsh とも
    `echo $'\'' ; cmd` の `cmd` は走る。`'...'` と同じに読むと 2 つ目の `'` で閉じ、3 つ目の `'` から
    残り全部を引用符の中と読んで `cmd` を落とす。
    """
    n = len(text) if limit is None else limit
    j = i + 2
    while j < n:
        if text[j] == "\\":
            j += 2
            continue
        if text[j] == "'":
            return j + 1
        j += 1
    return None


# --- シェルで読み方が割れる形の別の読み (`extract_candidate_readings`) -------------
#
# bash 3.2 と zsh で分解が割れ、どちらに合わせても、もう一方のシェルで走る CLI を落とす形がある。
# 既定の読みはこれまでどおりにし、割れる形があるときだけ別の読みでも分解して候補の和集合を取る。
#
# zsh の読み (`_ZSH_READING`):
#   - パラメータ展開 `${...}` の中の素の `{` を数え、対応する `}` では展開を閉じない
#     (`${x:-{} #}; cmd` の `cmd` は zsh でだけ走る。bash は最初の `}` で閉じ、後ろの ` #}; cmd` を
#     comment と読む)
_ZSH_READING = False
# bash の読み (`_BASH_READING`):
#   - 配列代入 `name=(...)` の閉じの直後の `#` は語の続き (`a=(1 2)# ; cmd` の `cmd` は bash でだけ
#     走る)。zsh は comment と読む (`a=(1 2)#'` + 改行 + `cmd` の `cmd` は zsh でだけ走る)。既定の
#     読みは comment (0.29.1 まで同じ)
#   - 配列代入の中の `(` は構文エラーで、行の残りを読み捨てる (既定の読みは読み続ける)
_BASH_READING = False
# ANSI-C の読み (`_ANSI_C_READING`): `$'...'` を ANSI-C 引用符として読み、中の `\'` で閉じない
# (bash 3.2 / zsh とも。`echo $'\'' ; cmd` の `cmd` は走る)。既定の読みは 0.29.1 までと同じく
# `$` + `'...'` と読む。既定の読みを置き換えると、`$'` の中の `\'` で引用符の向きが入れ替わる
# 形のうち、`$(` の中の comment などシェルで割れる読みと重なる形で、0.29.1 が候補にしていた
# CLI を落とす (差分 fuzz で 6 万件中 7 件)。そこで別の読みとして足す (bash / zsh の読みも
# ANSI-C で読む)。
_ANSI_C_READING = False

# トップレベルの `(` の種類。閉じ `)` の直後が語の続きかを決める。
_PAREN_SUBSHELL = "subshell"  # サブシェル・関数定義の `()`。閉じの後ろは語の先頭
_PAREN_PROCESS = "process"  # プロセス置換 `<(` / `>(`。閉じの後ろは語の続き (bash 3.2 / zsh とも)
_PAREN_ARRAY = "array"  # 配列代入 `name=(`。閉じの後ろはシェルで割れる (`_BASH_READING`)


def _param_expansion_end(text: str, i: int) -> int | None:
    """`text[i:]` が閉じたパラメータ展開 `${...}` なら、その直後の index。閉じていなければ None。

    入れ子は `${` (と `$(`) だけを数え、展開の中の素の `{` は数えない。bash (3.2 / 5.2) は
    素の `{` を数えずに最初の `}` で閉じ (`${x:-{}; cmd; echo }` の `cmd` は走る)、zsh は数える。
    閉じる位置が早い側 (bash) に合わせると、zsh で展開の中にある部分はこちらでは外に出て
    分割が増える (検証が増える側)。ただし外に出た部分の `#` は comment になり、zsh で
    走る後ろのコマンドを落とす (`${x:-{} #}; cmd`)。そこで `extract_candidates` は、素の `{` を
    数える zsh の読み方 (`_ZSH_READING`) でも分解して候補の和集合を取る。素の `{` が出たら 1 領域に
    しない方式は、中の `#` をトップレベルの comment と読んで後ろを落とす (`${x:-{ #}; cmd` の
    `cmd` は bash で走る) ので採らない。`$${` は 2 つ目の `$` からの `${` として数える (bash / zsh
    とも)。`$'...'` は ANSI-C 引用符として飛ばす (`$$'` も 2 つ目の `$` からの `$'` として読む。
    `${x:-$$'\''} ; cmd` の `cmd` は bash / zsh とも走る)。
    中の `${` / `$(` は `_skip_opaque` で飛ばし (閉じない・深さの上限なら外側も閉じない)、
    エスケープ・引用符・backtick も飛ばす。
    """
    n = min(len(text), i + _PARAM_EXPANSION_SCAN_LIMIT)
    j = i + 2
    braces = 0  # zsh の読み方で数える素の `{` の段数
    while j < n:
        c = text[j]
        if c == "\\":
            j += 2
            continue
        if _ANSI_C_READING and c == "$" and j + 1 < n and text[j + 1] == "'":
            end = _ansi_c_quote_end(text, j, n)
            if end is None:
                return None
            j = end
            continue
        if c == "$" and j + 1 < n and text[j + 1] in "({":
            # 展開の中の入れ子の展開とコマンド置換 (`${x:-${y}}` / `${x:-$(echo })}`)。
            # 中の `}` は外側を閉じない。
            end = _skip_opaque(text, j)
            if end is None or end > n:
                return None
            j = end
            continue
        if c in "'\"`":
            k = j + 1
            while k < n and text[k] != c:
                k += 2 if (c != "'" and text[k] == "\\") else 1
            if k >= n:
                return None
            j = k + 1
            continue
        if c == "{" and _ZSH_READING:
            braces += 1
        elif c == "}":
            if not braces:
                return j + 1
            braces -= 1
        j += 1
    return None


# --- シェル構文として解釈しない領域のスキップ (**この 1 箇所が唯一の判定**) -----
#
# quote / コマンド置換 / バッククォート / 算術評価の内側は「シェル構文もどき」が
# 現れても構文として解釈してはいけない。この判断を経路ごとに書くと必ず食い違う —
# v0.9.0 開発中に `split_on_operators` はクォートを追跡しているのに heredoc の
# 再スキャンが追跡しておらず、`--metadata '{"k":"<<X bar"}' <<EOF` の `X` を
# 先に delimiter として登録してしまい、**本文行が引数として解釈されて誤った
# コンテキストで検証が通る**という質の悪い失敗を起こしていた (R6 P2)。
def _skip_opaque(text: str, i: int) -> int | None:
    """`text[i]` から始まる「構文として解釈しない領域」の終端 index を返す。

    対象は backslash エスケープ / `'...'` / `"..."` / `` `...` `` / `$(...)` /
    閉じている `${...}` / `$$` / 算術評価 `(( ... ))`。該当しなければ None。
    未終端のクォート等は末尾までを 1 領域とみなす (bash も行を跨いで読み続ける)。
    """
    n = len(text)
    if i >= n:
        return None
    ch = text[i]
    if ch == "\\" and i + 1 < n:
        return i + 2
    if ch in "'\"":
        j = i + 1
        while j < n:
            if ch == '"' and text[j] == "\\" and j + 1 < n:
                j += 2
                continue
            if text[j] == ch:
                return j + 1
            j += 1
        return n
    if ch == "`":
        j = text.find("`", i + 1)
        return n if j == -1 else j + 1
    if ch == "$" and i + 1 < n and text[i + 1] == "$":
        # `$$` (PID)。後ろの `{` を `${` の始まりと読まない (`echo $${; cmd; echo }` の
        # `cmd` は bash / zsh とも走る。`${` と読むと最後の `}` まで 1 領域になり `cmd` が消える)。
        # 後ろの `'` も `$'` の始まりと読まない (`echo $$'\'' ; cmd '` の `cmd` は走らない)。
        return i + 2
    if _ANSI_C_READING and ch == "$" and i + 1 < n and text[i + 1] == "'":
        end = _ansi_c_quote_end(text, i)
        return n if end is None else end
    if ch == "$" and i + 1 < n and text[i + 1] in "({":
        memo = _DOLLAR_MEMO
        if memo.text is not text:
            memo.text = text
            memo.ends = {}
        end = memo.ends.get(i, _UNSET)
        if end is not _UNSET:
            return end  # type: ignore[return-value]
        if text[i + 1] == "(":
            return _command_substitution_end(text, i, memo)
        memo.depth += 1
        memo.brace += 1
        try:
            # パラメータ展開 `${...}`。中の `&` / `;` / `|` は演算子ではない
            # (`${x:-a&b}` を単独の `&` で切ると、後ろの option が別セグメントに移って
            # 誤ったコンテキストで照合される)。**閉じているものだけ**を 1 領域とみなす
            # (閉じない `${` は bash でも構文エラー。残りを飲み込むと検証が消える)。
            # 入れ子が深すぎるものも閉じていない扱い (分割が増える側)。
            end = (
                _param_expansion_end(text, i)
                if memo.depth <= _DOLLAR_NEST_LIMIT
                else None
            )
        finally:
            memo.depth -= 1
            memo.brace -= 1
        memo.ends[i] = end
        return end
    return _arithmetic_span(text, i)


def _comment_end(text: str, i: int) -> int:
    """`text[i]` の `#` から始まる comment の終わり (改行の位置。改行が無ければ末尾)。"""
    eol = text.find("\n", i)
    return len(text) if eol == -1 else eol


def _command_substitution_end(text: str, i: int, memo: _DollarMemo) -> int:
    """`text[i:]` の `$(` の閉じ `)` の直後の index。閉じなければ `len(text)` (残りを 1 領域)。

    入れ子の `$(` は再帰せず、開いている `$(` の位置を明示スタックに積んで 1 回の走査で辿る
    (`$(` を 1000 段ほど重ねると、再帰では Python の再帰の上限に当たって hook が内部エラーになり、
    検証をスキップしていた)。各 `$(` の終端は memo に残す (入れ子の `$(` を後から引き直しても
    走査し直さない)。開いている `$(` の段数は `memo.depth` に数え、中の `${` の深さの上限
    (`_DOLLAR_NEST_LIMIT`) の判定に使う。中の `${` / 引用符 / backtick などは `_skip_opaque` で
    飛ばす (`${` だけは再帰するが、その深さは上限で抑えてある)。
    """
    n = len(text)
    base = memo.depth
    starts = [i]
    parens = [1]
    memo.depth = base + 1
    # `#` から改行の手前までを comment として飛ばす (中の `)` / `'` / `$'\'` で `$(` を閉じたり
    # 引用符を始めたりしない。`x=$(true # don't` + 改行 + `)` の後ろのコマンドは bash 3.2 / zsh
    # とも走る)。comment と読むのは bash 3.2 と zsh の**両方**が comment と読む `#` だけ:
    #   - 素の空白・タブ・改行の直後と、トップレベルの `$(` の先頭
    #   - パラメータ展開 `${...}` の中では読まない (bash 3.2 は `${x:-$( #)}` の `#` を comment に
    #     しない。zsh は `$(echo ${ #)}` の `#` を comment にしない)
    #   - 行末が `\` の comment は読まない (bash 3.2 は `\` + 改行で comment を次の行まで続け、
    #     zsh は改行で閉じる)
    # 片方のシェルだけが comment と読む形 (`;` / `&` / `|` / `(` / `)`・算術評価の閉じ・入れ子の
    # `$(` の先頭の直後は zsh だけ、エスケープした空白の直後は bash 3.2 だけ) は、0.29.0 と同じく
    # comment にしない。どちらに倒しても、もう一方のシェルで走るコマンドを見失う形があり、
    # 0.29.0 で候補に出ていたものを落とさない側に揃える。
    comments = memo.brace == 0
    # `$(` の先頭。ここに来る `$(` は、トップレベルのものか `${...}` の中のもの (comments が偽) だけ
    # (`$(` の中の `$(` はこの走査が積んで辿る)。
    word_start = True
    brace_until = -1  # 1 文字ずつ読んでいる `${...}` の終わり (その中では comment を読まない)
    try:
        j = i + 2
        while j < n:
            if text[j] == "#" and word_start and comments and j >= brace_until:
                end = _comment_end(text, j)
                if text[end - 1] != "\\":
                    j = end
                    continue
            if text[j] == "$" and j + 1 < n and text[j + 1] == "(":
                cached = memo.ends.get(j, _UNSET)
                word_start = False  # 入れ子の `$(` の先頭と、置換の閉じの後ろ
                if cached is not _UNSET:
                    j = cached  # type: ignore[assignment]
                    continue
                starts.append(j)
                parens.append(1)
                memo.depth += 1
                j += 2
                continue
            inner = _skip_opaque(text, j)
            if (
                inner is not None
                and text.startswith("${", j)
                and ")" in text[j:inner]
            ):
                # bash 3.2 は `$(` の中の `${...}` にある `)` で `$(` を閉じる
                # (`echo $(echo ${x:-)}` + 改行 + `aws ...` の aws は走る)。`)` を含む
                # `${...}` は 1 領域にせず、1 文字ずつ読んで `)` を数える (閉じる位置が
                # 早い側。zsh で `$(` の中にある部分は分割が増える側に出る)。
                brace_until = max(brace_until, inner)
                inner = None
            if inner is not None and inner > j:
                if not (text[j] == "\\" and text[j + 1] == "\n"):
                    # 行継続 (`\` + 改行) はその前の状態を引き継ぐ。
                    word_start = False
                j = inner
                continue
            word_start = text[j] in " \t\n"
            if text[j] == "(":
                parens[-1] += 1
            elif text[j] == ")":
                parens[-1] -= 1
                if parens[-1] == 0:
                    parens.pop()
                    memo.ends[starts.pop()] = j + 1
                    memo.depth -= 1
                    if not starts:
                        return j + 1
            j += 1
        # 閉じないまま尽きた: 開いている `$(` はどれも残り全部 (再帰版と同じ)。
        for start in starts:
            memo.ends[start] = n
        return n
    finally:
        memo.depth = base


# --- heredoc の開始 (`<<[-]word`) ------------------------------------------
#
# `man 1 bash` Here Documents 節の逐語: 形式は `<<[-]word`、本文は「word のみを
# 含む行」まで。「If any characters in word are quoted, the delimiter is the
# result of quote removal on word」。
#
# つまり word は**シェルの 1 語**であり、`E"OF"` のように隣接する断片の連結で
# 書ける (結果は `EOF`)。断片の先頭だけを読むと delimiter を読み違え、一致する
# 行が現れないまま**後続コマンドを本文として飲み込む** = 検証が消える。
_HEREDOC_WORD_STOP = " \t\n;&|<>()"


def _scan_heredoc_word(text: str, i: int) -> tuple[str | None, int]:
    r"""`text[i:]` の先頭にあるシェル語を読み、(quote 除去後の delimiter, 次の index)。

    連結された断片をすべて連結してから quote を除去する:
      `EOF` / `'EOF'` / `"EOF"` / `\EOF` / `E"OF"` / `E'OF'` / `"EO"F` / `$'EOF'`
    いずれも `EOF` に解決する。クォートが閉じない等で解決できないときは
    (None, i) を返し、**heredoc と見なさない** (本文行が候補になる = 過剰検証側)。
    """
    n = len(text)
    parts: list[str] = []
    while i < n:
        ch = text[i]
        if ch in _HEREDOC_WORD_STOP:
            break
        if ch == "$" and i + 1 < n and text[i + 1] in "'\"":
            quote = text[i + 1]
            if quote == "'":
                # 中の `\'` では閉じない (`<<$'E\'F'` の delimiter は `E'F`)。
                close = _ansi_c_quote_end(text, i)
                end = -1 if close is None else close - 1
            else:
                end = text.find(quote, i + 2)
            if end == -1:
                return None, i
            body = text[i + 2:end]
            if quote == "'":
                # ANSI-C quoting: エスケープを展開してから連結する。literal のまま
                # 使うと `$'E\x4fF'` の terminator (`EOF`) を見つけられず、
                # 後続コマンドを本文として飲み込む (R6 P1)。
                expanded = _expand_ansi_c(body)
                if expanded is None:
                    return None, i  # 解釈不能 → heredoc と見なさない
                parts.append(expanded)
            else:
                # `$"..."` は locale 翻訳。C/POSIX ロケールでは `$` が無視されるだけ。
                parts.append(body)
            i = end + 1
            continue
        if ch in "'\"":
            end = text.find(ch, i + 1)
            if end == -1:
                return None, i
            parts.append(text[i + 1:end])
            i = end + 1
            continue
        if ch == "\\" and i + 1 < n:
            parts.append(text[i + 1])
            i += 2
            continue
        parts.append(ch)
        i += 1
    word = "".join(parts)
    if not word:
        return None, i
    return word, i


def _scan_heredoc_start(text: str, i: int) -> tuple[str, bool, int] | None:
    """`text[i:]` が `<<[-]word` なら (delimiter, tab 除去するか, 次の index)。"""
    n = len(text)
    if i + 1 >= n or text[i] != "<" or text[i + 1] != "<":
        return None
    if i + 2 < n and text[i + 2] == "<":
        return None  # here-string `<<<` は heredoc ではない
    j = i + 2
    dash = False
    if j < n and text[j] == "-":
        dash = True
        j += 1
    while j < n and text[j] in " \t":
        j += 1
    delim, end = _scan_heredoc_word(text, j)
    if delim is None:
        return None
    return delim, dash, end


def _find_heredoc_end(command: str, i: int, delim: str, strip_tabs: bool) -> int | None:
    """delimiter 行の**次**の index を返す。terminator が無ければ None。

    None のときは呼び出し側が heredoc として扱わずに通常の改行分割へ戻す。
    「terminator が見つからなければ末尾まで飲み込む」方式にすると、delimiter の
    誤検出 (算術シフト等) がそのまま「以降すべて検証しない」に化けるため、
    **実際に閉じている heredoc だけを heredoc として扱う**。
    """
    n = len(command)
    while i < n:
        eol = command.find("\n", i)
        end = n if eol == -1 else eol + 1
        line = command[i:end - 1] if eol != -1 else command[i:]
        if (line.lstrip("\t") if strip_tabs else line) == delim:
            return end
        i = end
    return None


def split_on_operators(command: str) -> list[str]:
    """`&&`, `||`, `;`, `|`, `|&`, 単独の `&`, `\\n` でトップレベル分割。

    区切りの演算子も要るときは `split_with_separators` を使う (分割の規則は共有)。
    """
    return [seg for seg, _sep in split_with_separators(command)]


# 「リスト」(後続のコマンドとは別に完結する単位) を閉じる区切り。`&&` / `||` / `|` / `|&`
# は同じリストの中の区切り。単独の `&` はリスト全体をバックグラウンド (サブシェル) で
# 走らせるので、その中の `cd` は後続に効かない (`core/workdir.py` の `segment_dirs`)。
LIST_TERMINATORS = frozenset({";", "\n", "&", ""})
BACKGROUND = "&"


def split_with_separators(command: str) -> list[tuple[str, str]]:
    """トップレベルで分割し、各セグメントと**その直後の区切り**の組を返す。

    区切りは `&&` / `||` / `;` / `|` / `|&` / `&` (単独 = バックグラウンド) / `\\n` /
    `""` (末尾)。空のセグメントは落とす。

    単独の `&` は次のものと区別する (どれも区切りではない):

    - `&&` (AND リスト)
    - `>&` / `<&` / `2>&1` (fd の複製。直前が引用符・エスケープの外の `>` / `<`)
    - `&>` / `&>>` (stdout と stderr のリダイレクト)
    - `|&` (`2>&1 |` の略記。`|` と同じパイプの区切りとして扱う)
    - 引用符・`$(...)`・`${...}`・バッククォート・算術・エスケープ (`\\&`) の中の `&`
      (`_skip_opaque` がまとめて飛ばす)

    quote / `$(...)` / `${...}` / バッククォート / 算術評価 `(( ... ))` の内側は
    **シェル構文として解釈しない**。この判断は `_skip_opaque` に一本化してあり、
    heredoc の再スキャン (`_strip_heredoc_bodies`) や括弧の均衡判定
    (`_has_unbalanced_closer`) も同じ関数を通す。経路ごとに書くと必ず食い違う。

    unquoted な `#` (行頭 / 空白 / 演算子の直後に来るもの) 以降改行までは
    bash コメントとして無視する。

    heredoc (`cat > x.sh <<'EOF'` 〜 `EOF`) の本文は**改行で分割せず**、開始行と
    同じセグメントに取り込む。取り込まないと本文中の 1 行 (`gh release create v1`
    等) が独立した候補セグメントになり、スクリプトや PR 本文を heredoc で書く
    だけで検証が走って誤 deny される。here-string (`<<<`) は heredoc ではないので
    対象外。同一行に複数の heredoc (`cmd <<A <<B`) がある形も宣言順に取り込む。
    """
    segments: list[tuple[str, str]] = []
    buf: list[str] = []
    i = 0
    n = len(command)
    pending_heredocs: list[tuple[str, bool]] = []
    # 直前に buf へ入れたのが引用符・エスケープの外の `>` / `<` か (`2>&1` / `<&3` の判定)。
    # `command[i - 1]` で見ると `\>&` (エスケープした `>` の後の背景実行) を取り違える。
    after_redirect = False
    # 次の文字が語の先頭か (そこの `#` だけが comment)。直前の 1 文字ではなく、直前に読んだものの
    # 種類で決める: エスケープ (`\;` / `\)` / `\ `)・`$(...)`・`$((...))`・引用符の直後は語の続き
    # (`echo $(true)# ; cmd` / `echo \)# ; cmd` の `cmd` は bash 3.2 / zsh とも走る)。トップレベルの
    # 算術評価 `((...))` の直後は語の先頭 (`((1))# ; cmd` の `cmd` は両方で走らない)。行継続
    # (`\` + 改行) は前の状態を引き継ぐ (`echo a\` + 改行 + `#; cmd` の `cmd` は走る)。
    word_start = True
    # 開いている `(` の種類 (`_PAREN_*`)。閉じ `)` の後ろが語の続きかを決める。
    # 要素は (種類, 開いたときのセグメント数)。
    parens: list[tuple[str, int]] = []
    prev_plain = ""  # 直前に buf へ 1 文字ずつ入れた文字 (`<(` / `=(` の判定)

    def flush(sep: str) -> None:
        segments.append(("".join(buf), sep))
        buf.clear()

    while i < n:
        # quote / 置換 / 算術は 1 領域としてそのまま buf へ (構文解釈しない)。
        opaque = _skip_opaque(command, i)
        if opaque is not None and opaque > i:
            after_redirect = False
            if command[i] == "\\" and i + 1 < n and command[i + 1] == "\n":
                # **quote 外の行継続 (行末の `\` + 改行) はシェルと同じく取り除く。**
                # 残すと候補文字列に改行が残り、**改行を跨げない判定表エントリだけが
                # 死ぬ**。行末 `\` で折り返した `aws ssm get-parameter --name n
                # --with-decryption` は DISCLOSING (`.*` が改行を跨げない) が外れ、
                # 1 行目だけで一致する QUERY の `get-*` に落ちて検証が deny から
                # 警告に緩む。折り返した `aws configure export-credentials` /
                # `kubectl cluster-info dump` も同型 (`\s+` が `\` を食えない)。
                #
                # 空白 1 個への置換ではなく**削除**する。置換すると語の途中で
                # 折り返した形 (`aws configure exp` + 改行 + `ort-credentials`) が
                # `aws configure exp ort-credentials` に化けて READONLY の
                # `configure` に当たり、実際に走る開示形が素通しする。削除なら
                # シェルの結果 (`aws configure export-credentials`) と一致する。
                # 継続の前後にあった空白・インデントは残るので語の区切りは
                # 失われない。quote 内の継続は畳まない (quote 領域は
                # `_skip_opaque` が 1 領域で返すのでここには来ない)。
                i = opaque
                continue
            # 算術評価 `((...))` の後ろだけが語の先頭。`<((1))` / `>((1))` はプロセス置換
            # (`echo <((1))# ; cmd` の `cmd` は bash 3.2 / zsh とも走る)。
            word_start = command[i] == "(" and prev_plain not in ("<", ">")
            prev_plain = ""
            buf.append(command[i:opaque])
            i = opaque
            continue

        ch = command[i]
        nxt = command[i + 1] if i + 1 < n else ""

        if ch == "#" and word_start:
            while i < n and command[i] != "\n":
                i += 1
            continue

        if ch == "<" and nxt == "<":
            # here-string `<<<` は heredoc ではない (本文行を持たない)。
            if i + 2 < n and command[i + 2] == "<":
                buf.append("<<<")
                word_start = False
                prev_plain = ""
                i += 3
                continue
            found = _scan_heredoc_start(command, i)
            if found is not None:
                delim, dash, hd_end = found
                pending_heredocs.append((delim, dash))
                buf.append(command[i:hd_end])
                word_start = False
                prev_plain = ""
                i = hd_end
                continue
            # delimiter を解決できない `<<` はそのまま流す = heredoc と見なさない
            # (本文行が候補になる = 過剰検証側)。
            buf.append("<<")
            word_start = False
            prev_plain = ""
            i += 2
            continue

        if ch == "\n" and pending_heredocs:
            # **閉じている heredoc だけ**を本文として取り込む。terminator を
            # 探してから取り込むことで、delimiter の誤検出が「以降すべて検証
            # しない」に化けるのを防ぐ (誤検出時は下の通常分割にそのまま落ちる)。
            body_end = i + 1
            for delim, strip_tabs in pending_heredocs:
                found_end = _find_heredoc_end(command, body_end, delim, strip_tabs)
                if found_end is None:
                    body_end = None
                    break
                body_end = found_end
            pending_heredocs = []
            if body_end is not None:
                buf.append(command[i:body_end])
                i = body_end
                # delimiter 行の改行はトップレベルの区切りなので、ここでセグメントを
                # 閉じる。閉じないと heredoc の**次**のコマンドが吸収される。
                flush("\n")
                word_start = True
                prev_plain = ""
                continue

        # heredoc の宣言から本文の終わりまでは、途中に演算子が来ても**セグメントを
        # 切らない**。切ると本文が後続セグメントに付き、あとで再分割されて
        # 「データとして書いているだけの行」が実行可能な候補になる (R7 B)。
        # 例: `cat <<EOF; echo done\ngh pr create\nEOF` の `gh pr create` は本文。
        # 宣言と本文を 1 つの不透明なセグメントに保ち、本文の除去は
        # `_strip_heredoc_bodies` に任せる (宣言の後ろに続く実コマンドは、本文除去後の
        # 再分割で改めて候補になるので取りこぼさない)。
        if not pending_heredocs:
            if ch == "&" and nxt == "&":
                flush("&&")
                word_start = True
                prev_plain = ""
                i += 2
                continue
            if ch == "|" and nxt in "|&" and nxt:
                flush("|" + nxt)
                word_start = True
                prev_plain = ""
                i += 2
                continue
            if ch == "&" and not after_redirect and nxt != ">":
                # 単独の `&` (バックグラウンド実行)。0.28.0 までは区切りに数えず、
                # `true & kubectl apply ...` が `true` のセグメントに畳まれて後ろの CLI が
                # どれも検証されなかった。`>&` / `<&` (fd の複製) と `&>` (リダイレクト) は
                # 区切りではない。
                flush("&")
                word_start = True
                prev_plain = ""
                i += 1
                continue
            if ch in ";|\n":
                flush(ch)
                word_start = True
                prev_plain = ""
                i += 1
                continue

        if ch == "(":
            if _BASH_READING and parens and parens[-1][0] == _PAREN_ARRAY:
                # bash 3.2 は配列代入の中の `(` を構文エラーにし、その行の残りを読み捨てて
                # 次の行から続ける (`a=(x (y) 'q` + 改行 + `cmd` の `cmd` は bash でだけ走る)。
                while i < n and command[i] != "\n":
                    i += 1
                parens.clear()
                word_start = True
                prev_plain = ""
                continue
            if prev_plain in ("<", ">"):
                kind = _PAREN_PROCESS
            elif prev_plain == "=":
                kind = _PAREN_ARRAY
            else:
                kind = _PAREN_SUBSHELL
            parens.append((kind, len(segments)))
            word_start = True
        elif ch == ")":
            kind, opened_at = parens.pop() if parens else (_PAREN_SUBSHELL, -1)
            if opened_at != len(segments):
                # 開いてから区切りをまたいだ (`<(true` + 改行 + `aws ...)#`)。閉じの直後は
                # 0.29.1 までと同じく語の先頭として読む (後ろが中のコマンドの続きに付くのを避ける)。
                word_start = True
            elif kind == _PAREN_ARRAY:
                word_start = not _BASH_READING
            else:
                word_start = kind == _PAREN_SUBSHELL
        else:
            word_start = ch in " \t\n;&|"
        buf.append(ch)
        after_redirect = ch in "<>"
        prev_plain = ch
        i += 1

    flush("")
    return [(seg.strip(), sep) for seg, sep in segments if seg.strip()]


def _scan_value_end(cmd: str, start: int) -> int | None:
    """代入値の終端 index を返す。$() や backtick が途中にあれば None (保守的 stop)。

    0.29.9 までの読み。0.29.10 からは、先頭の代入を剥がす `_parse_leading_env` は値の終端を
    `_assignment_value_end` で求め、この関数は「0.29.9 が剥がすのをやめた値か」の判定
    (値を集めない・`_LEGACY_VALUE_READING`) と、代入だけのセグメントの判定
    (`_strip_command_path`) に使う。区切りで値を終える読み (`_GLUED_SEPARATOR_READING`。v0.36.12) では、
    `_assignment_value_end` と同じく空白なしで次の語を続けた区切りでも値を終える。
    """
    i = start
    n = len(cmd)
    in_sq = False
    in_dq = False
    while i < n:
        ch = cmd[i]
        if ch == "\\" and not in_sq and i + 1 < n:
            i += 2
            continue
        if _ANSI_C_READING and ch == "$" and not in_sq and not in_dq:
            # `$'...'` は ANSI-C 引用符 (中の `\'` で閉じない。`A=$'\'' aws ...` の aws は走る)。
            # `$$'` は `$$` の後ろの普通の引用符 (`_skip_opaque` と同じ)。
            if cmd.startswith("$$'", i):
                i += 2
                continue
            if cmd.startswith("$'", i):
                end = _ansi_c_quote_end(cmd, i)
                i = n if end is None else end
                continue
        if ch == "'" and not in_dq:
            in_sq = not in_sq
            i += 1
            continue
        if ch == '"' and not in_sq:
            in_dq = not in_dq
            i += 1
            continue
        if in_sq or in_dq:
            i += 1
            continue
        if ch == "$" and i + 1 < n and cmd[i + 1] == "(":
            return None
        if ch == "`":
            return None
        if ch in " \t":
            return i
        if _GLUED_SEPARATOR_READING and _glued_separator_at(cmd, i):
            return i
        i += 1
    return i


# 値の直後に空白なしで区切りを続けたとき、値を終える区切りの文字 (`_glued_separator_at`。v0.36.12)
_GLUE_CHARS = ";&|\n"


def _glued_separator_at(cmd: str, i: int) -> bool:
    """`cmd[i]` が分割 (`split_with_separators`) の区切りの文字で、区切りの文字の並びの直後に空白・タブ以外の
    文字が続くか (v0.36.12。`_GLUED_SEPARATOR_READING`)。

    `&` は fd の複製 (`>&` / `<&`。エスケープした `\\>` の後ろは除く) とリダイレクト (`&>`) のときは区切りではない
    (分割と同じ)。並びの後ろが空白か末尾の形 (`X=1; aws ...` / `X=1;`) は当たらない (既定の読みのまま)。呼び出し側は
    引用符・置換の外の位置で呼ぶ。
    """
    ch = cmd[i:i + 1]
    if not ch or ch not in _GLUE_CHARS:
        return False
    if ch == "&" and (cmd[i + 1:i + 2] == ">" or (i > 0 and cmd[i - 1] in "<>" and not _escaped(cmd, i - 1))):
        return False
    j, n = i, len(cmd)
    while j < n and cmd[j] in _GLUE_CHARS:
        j += 1
    return j < n and cmd[j] not in " \t"


def _escaped(cmd: str, j: int) -> bool:
    """`cmd[j]` の直前に `\\` が奇数個並ぶか (`cmd[j]` がエスケープされているか。v0.36.12)。"""
    k = j
    while k > 0 and cmd[k - 1] == "\\":
        k -= 1
    return (j - k) % 2 == 1


def _assignment_value_end(cmd: str, start: int, glued: bool | None = None) -> int:
    """先頭の代入の値の終端 index (引用符・置換・展開の外の空白かタブの位置。無ければ末尾) (v0.29.10)。

    値の中のコマンド置換 `$(...)`・backtick・算術展開 `$((...))`・閉じたパラメータ展開 `${...}`・
    引用符・エスケープは、分割 (`split_with_separators`) と同じ `_skip_opaque` で 1 領域として飛ばす
    (中の空白で値を終えない)。0.29.9 までの `_scan_value_end` は `$(` / backtick で読むのをやめ、
    `${Y:-a b}` は中の空白で値を終えていたので、後ろのコマンド (`X=$(z) aws s3 rm ...` の aws) を
    候補にしていなかった。bash 3.2 / zsh -f とも、値を評価してから後ろのコマンドを走らせる。

    `(` は 1 文字として読む (`_skip_opaque` の算術評価 `((...))` の読みを値に当てない。0.29.9 と
    同じく、配列の値の形にならない `(` は値の一部)。閉じない引用符・`$(`・backtick は末尾までを
    値とする (呼び出し側は後ろにコマンドが無いとして剥がさない)。

    `glued` が真なら、引用符・置換の外の、空白なしで次の語を続けた区切り (`_glued_separator_at`) でも値を終える
    (v0.36.12)。None なら区切りで値を終える読み (`_GLUED_SEPARATOR_READING`) のときだけ。
    """
    if glued is None:
        glued = _GLUED_SEPARATOR_READING
    i = start
    n = len(cmd)
    while i < n:
        ch = cmd[i]
        if ch in " \t":
            return i
        if glued and _glued_separator_at(cmd, i):
            return i
        if ch != "(":
            end = _skip_opaque(cmd, i)
            if end is not None and end > i:
                i = end
                continue
        i += 1
    return n


def _double_quote_end(text: str, i: int) -> int:
    """`text[i]` の `"` の閉じの直後。閉じなければ末尾 (v0.36.7。v0.36.10 で `core/workdir.py` から移した)。

    中の `$(...)` / `${...}` / backtick は `_skip_opaque` で 1 つの塊として飛ばす (シェルは置換の中を新しい引用の
    文脈として読むので、`"$(printf "%s %s" "$A")"` は 1 語)。`_skip_opaque` の `"` は中の次の `"` で閉じるので、
    それで語を分けると置換の中の引用符の中の空白で語を切り、`%s" "$A")"` を名前を読めない語と読む。
    `$$` は PID で、後ろの `(` / `{` を置換の始まりと読まない (`_skip_opaque` と同じ。`"$$(" a ")"` を zsh -f は
    ここで語に分け、bash 3.2 は 1 語に読む。語を多く分ける側 = 名前を読めない語を見落とさない側に倒す)。
    """
    j, n = i + 1, len(text)
    while j < n:
        ch = text[j]
        if ch == "\\" or (ch == "$" and text[j + 1:j + 2] == "$"):
            j += 2
            continue
        if ch == '"':
            return j + 1
        if ch == "`" or (ch == "$" and text[j + 1:j + 2] in ("(", "{")):
            end = _skip_opaque(text, j)
            if end is not None and end > j:
                j = end
                continue
        j += 1
    return n


def _shell_word_end(text: str) -> int:
    """`text` の頭のシェルの語 (引用符を外す前) の終わりの index (v0.36.10)。

    引用符・置換 (`_skip_opaque`。二重引用符は中の置換の引用符を数える `_double_quote_end`) の外の空白かタブで終える
    (`core/workdir.py` の `_shell_words` と同じ読み。セグメントの中に引用符・置換の外の改行は無い)。
    """
    i, n = 0, len(text)
    while i < n:
        ch = text[i]
        if ch in " \t":
            return i
        if ch == '"':
            i = _double_quote_end(text, i)
            continue
        end = _skip_opaque(text, i)
        i = end if end is not None and end > i else i + 1
    return n


def _unquote_env_value(raw: str) -> str | None:
    """env 代入値の shell quote を除去する。

    `prod` → `prod`, `"a b"` → `a b`, `a"b"c` → `abc`, `""` → ``。
    quote 除去後に未展開の変数参照 (`$VAR`) が残る値は静的に解決できないため
    None を返す (= 収集しない)。値に `$(` / backtick がある代入 (`_scan_value_end` が
    None を返すもの) は、呼び出し側 (`_parse_leading_env`) がここへ渡さずに集めない。
    """
    try:
        parts = shlex.split(raw)
    except ValueError:
        return None
    value = "".join(parts) if parts else ""
    if "$" in value:
        return None
    return value


# 代入の頭 (`NAME=` / `NAME+=` / `NAME[...]=`)。group 2 は添字、group 3 は `+`。
_ASSIGNMENT_HEAD = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*)(\[[^\]\s]*\])?(\+)?=")


def _array_value_end(cmd: str, start: int) -> int | None:
    """`cmd[start]` の `(` から始まる配列の値の閉じ `)` の直後。閉じなければ None。

    引用符・置換・エスケープは `_skip_opaque` で飛ばす (中の `)` で閉じない)。入れ子の `(` は
    数える (bash 3.2 は構文エラーにするが、閉じる位置を早めると後ろを値に含めない側になる)。
    """
    depth = 0
    i = start
    n = len(cmd)
    while i < n:
        opaque = _skip_opaque(cmd, i)
        if opaque is not None and opaque > i:
            i = opaque
            continue
        if cmd[i] == "(":
            depth += 1
        elif cmd[i] == ")":
            depth -= 1
            if depth == 0:
                return i + 1
        i += 1
    return None


def _expand_assignment_tilde(raw: str, home: str) -> str:
    """代入の値 (引用符を外す前の生の文字列) の、シェルが展開する `~` を `home` に置き換える (v0.29.5)。

    展開するのは、値の先頭か引用符の外の `:` の直後にある引用符の外の `~` で、その直後が値の終わり・
    引用符の外の `/`・引用符の外の `:` のものだけ (`K=~/a:~/b` → `<home>/a:<home>/b`)。bash 3.2 と
    zsh -f で読みが一致する形に限る。引用符の中の `~` (`'~/a'` / `"~/a"` / `\\~/a`)、語の途中の `~`
    (`a~/b`) は両方のシェルが展開しない。引用符付きの `:` の後 (`x':'~/b`)、`~` の直後が引用符
    (`~"/a"` / `~''/a` / `~\\/a`) の形は zsh だけが展開し、`~user` / `~+` / `~-` は HOME 以外の行き先に
    なる。これらは置き換えずに残す (0.29.4 までと同じ読み)。

    `home` は shell の 1 語に quote して差し込む (後段の `_unquote_env_value` が引用符を外す)。
    引用符が閉じない値はそのまま返す。
    """
    out: list[str] = []
    i = 0
    n = len(raw)
    at_start = True
    while i < n:
        c = raw[i]
        if at_start and c == "~" and (i + 1 == n or raw[i + 1] in "/:"):
            out.append(shlex.quote(home))
            i += 1
            at_start = False
            continue
        at_start = False
        if c == "\\":
            out.append(raw[i:i + 2])
            i += 2
            continue
        if c == "'":
            j = raw.find("'", i + 1)
            if j < 0:
                return raw
            out.append(raw[i:j + 1])
            i = j + 1
            continue
        if c == '"':
            j = i + 1
            while j < n and raw[j] != '"':
                j += 2 if raw[j] == "\\" else 1
            if j >= n:
                return raw
            out.append(raw[i:j + 1])
            i = j + 1
            continue
        if c == ":":
            at_start = True
        out.append(c)
        i += 1
    return "".join(out)


# `~` の展開を見送るコマンドの印 (v0.29.5)。`HOME` の語 (前の段の `HOME=/x;` / `export HOME=...` /
# 同じ行頭の `HOME=/x KUBECONFIG=~/a` (bash は元の HOME、zsh は新しい HOME で展開する) など) か、
# 別のファイルや文字列をシェルとして読むコマンド (`. <file>` / `source` / `eval`。HOME を変えうる) があると、
# 実行時の `~` が hook の HOME と同じだと言えない。多めに当たっても 0.29.4 までの読みに戻るだけ。
# `HOME` は名前の一部 (`XDG_CONFIG_HOME` / `FOO_HOME` / `HOMEBREW_PREFIX`) と、読むだけの `$HOME` /
# `${HOME}` には当てない (HOME を変えない)。`${HOME:=x}` / `${HOME=x}` / zsh の `${HOME::=x}` は
# 代入しうるので当てる。
# `.` はファイルを読むときだけ数える: 後ろに空白と読み込むファイル名らしい語 (`-` / `#` / 区切りで
# 始まらない語) が続くとき、`. --` のとき、コマンドの位置 (行頭・区切りや予約語の後) で `-` 始まりの
# 語が続くとき。引数の `.` (`kubectl apply -k .` / `git add . &&` / `find . -name x` / `cd .`) は
# HOME を変えないので数えない (数えると普段の形で 0.29.4 と同じ誤 deny が残る)。
_TILDE_UNSURE = re.compile(
    r"(?<![A-Za-z0-9_${])HOME(?![A-Za-z0-9_])|\$\{HOME:{0,2}="
    r"|(?:^|[\s;&|(){}`])\.(?=\s+(?:[^\s;&|)#-]|--(?:\s|$)))"
    r"|(?:^|[;&|(){}`!]|\b(?:then|do|else|elif|if|while|until|command|builtin|time)\s)\s*\.\s+-"
    r"|(?:^|[\s;&|(){}`])(?:source|eval)(?=[\s;&|)]|$)"
)


def tilde_home(command: str) -> str | None:
    """コマンドの行頭の代入の `~` を展開するときの HOME (v0.29.5)。展開しないなら None。

    hook の env の HOME が空・未設定、`$` を含む、またはコマンドが HOME を変えうる (`_TILDE_UNSURE`)
    ときは None。
    """
    home = os.environ.get("HOME")
    if not home or "$" in home or _TILDE_UNSURE.search(command):
        return None
    return home


def expand_word_tilde(candidate: str, home: str) -> str:
    """候補の語のうち、シェルが HOME に展開する `~` で始まる語の `~` を `home` に置き換える (v0.29.6)。

    `kubectl --kubeconfig ~/.kube/x.yaml` の `~/...` は独立した語なので、シェルは HOME に展開して
    CLI に渡す。0.29.5 までの hook は生の `~/...` を相対パスとして読んでいた。

    展開するのは、語の先頭にある引用符の外の `~` で、その直後が語の終わり (空白か文字列の終わり) か
    引用符の外の `/` のものだけ。bash 3.2 と zsh -f で読みが一致する形に限る (どちらも展開しない形と、
    zsh だけが展開する形は置き換えずに残す):

    - 引用符の中 (`'~/a'` / `"~/a"` / `\\~/a`)、語の途中 (`a~/b` / `--kubeconfig=~/a` / `-c~/a`)、
      2 つ目以降の `:` の後 (`~/a:~/b` の 2 つ目) は、両方のシェルが展開しない
    - `~` の直後が引用符 (`~"/a"` / `~''/a` / `~\\/a`) か `:` (`~:x`)、`~-` は bash と zsh で読みが割れる
    - `~user` / `~+` は HOME 以外の行き先になる

    語の切れ目は `shlex.split` (option の走査が使う分割) と同じ規則で数える。`home` は shell の 1 語に
    quote して差し込むので、分割の結果の語の数は変わらない。引用符が閉じない候補・`$'` を含む候補は
    そのまま返す (分割器と読みが割れる)。
    """
    if "$'" in candidate:
        return candidate
    out: list[str] = []
    i = 0
    n = len(candidate)
    at_start = True
    while i < n:
        c = candidate[i]
        if at_start and c == "~" and (i + 1 == n or candidate[i + 1] in " \t\n/"):
            out.append(shlex.quote(home))
            i += 1
            at_start = False
            continue
        if c == "\\":
            out.append(candidate[i:i + 2])
            i += 2
            at_start = False
            continue
        if c == "'":
            j = candidate.find("'", i + 1)
            if j < 0:
                return candidate
            out.append(candidate[i:j + 1])
            i = j + 1
            at_start = False
            continue
        if c == '"':
            j = i + 1
            while j < n and candidate[j] != '"':
                j += 2 if candidate[j] == "\\" else 1
            if j >= n:
                return candidate
            out.append(candidate[i:j + 1])
            i = j + 1
            at_start = False
            continue
        at_start = c in " \t\n"
        out.append(c)
        i += 1
    return "".join(out)


# 0.29.9 までの代入の値の読み (`_LEGACY_VALUE_READING`)。先頭の代入の値に `$(` / backtick があると
# 剥がすのをやめ、値の終端は `_scan_value_end` で求める (空白を含む `${...}` は中の空白で値を終える)。
# 既定の読みは 0.29.10 から値を読まずに飛ばし、後ろのコマンドを候補にする。0.29.9 の読みが
# コマンドの候補を作っていた形は 2 つある:
#   - 剥がすのをやめた代入の語にパスがあると、`_strip_command_path` が basename に揃えて置換の中の
#     パス付き CLI を候補にしていた (`X=$(/usr/bin/firebase deploy) aws ...` の
#     `firebase deploy) aws ...`。`_inner_path_command`)
#   - 空白を含む `${...}` の中の語から読み直していた (`X=${Y:- aws s3 rm x} gh ...` の
#     `aws s3 rm x} gh ...`)
# 既定の読みがこの形の代入を読んだとき (`_LEGACY_VALUE_SEEN`) だけ、この読みでも分解して候補の和集合を
# 取る (`extract_candidate_readings`。0.29.9 が候補にしていたものを落とさない)。値に `$(` / backtick が
# あるそれ以外の代入では、0.29.9 の候補は `NAME=` で始まる文字列のままで、どの CLI にも一致しない。
_LEGACY_VALUE_READING = False
# 分解の間に、上の形の代入を読んだか。
_LEGACY_VALUE_SEEN = False
# 0.36.7 までの代入だけの行の候補の読み (`_ASSIGNMENT_TAIL_READING`。v0.36.8)。既定の読みは代入だけの行の
# 先頭の代入から後ろを、basename に揃えずに候補にする (`_parse_leading_env` と `_normalize_segment_chdir`)。0.36.7
# までは最初に値を飛ばした代入 (無ければ最後の代入) から後ろを候補にしていて、前者の先頭の語を
# `_strip_command_path` が basename に揃えると、置換の中のパス付き CLI が候補になっていた
# (`X=1 Y=$(/usr/bin/firebase deploy)` の `firebase deploy)`)。既定の読みがその形の行を読んだとき
# (`_ASSIGNMENT_TAIL_SEEN`) だけ、この読みでも分解して候補の和集合を取る (0.36.7 が候補にしていたものを落とさない)。
# 0.29.9 の読み (`_LEGACY_VALUE_READING`) では代わりにならない (空白を含む `${...}` を前に置いた行
# (`A=${B:- x y} C=$(/usr/bin/aws s3 rm s3://b/k)`) は、そこで値を終えて別の候補になる)。
_ASSIGNMENT_TAIL_READING = False
_ASSIGNMENT_TAIL_SEEN = False
# 直前の `_parse_leading_env` が代入だけの行の、先頭の代入から後ろを返したか (v0.36.8)。`_normalize_segment_chdir` は
# その文字列を `_strip_command_path` で basename に揃えない。揃えると、先頭の代入の値の置換の中のパス
# (`AWS_PROFILE=$(/bin/cat .p)` の `cat .p)`) が候補になり、`core/workdir.py` の `_env_names_changed` が代入の名前を
# 読めない (0.36.7 までは、この形の AWS_PROFILE を後ろの aws への上書きに数えていなかった)。
_ASSIGNMENT_ONLY_RETURNED = False
# 区切りで値を終える読み (`_GLUED_SEPARATOR_READING`。v0.36.12)。既定の読みは代入の値を空白とタブでしか終えないので、
# 値の直後に空白なしで区切りと次の語を続けた形 (シェル経由の wrapper の中身の `watch 'X=1;aws s3 rm ...'` /
# `npx -c 'X=1&&aws ...'`) では、値を `1;aws` と読んで後ろの CLI を候補にしていなかった (最上位の `X=1;aws ...` は
# 先に区切りで分けるので当たらない)。
# シェル (bash 3.2 / zsh -f) は区切りで語を終え、`X=1` の代入だけの段と aws の段に分ける。この読みでは、引用符・置換の
# 外の区切り (`_glued_separator_at`) で値を終え、その代入の行を代入だけの段として返す (呼び出し側が区切りで分け直す)。
# 既定の読みがその形の値を読んだとき (`_GLUED_SEPARATOR_SEEN`) だけ、この読みでも分解して候補の和集合を取る
# (`extract_candidate_readings`。既定の読みの候補は落とさない)。区切りの後ろに空白がある形 (`watch 'X=1; aws ...'`) は
# 既定の読みが後ろの CLI を候補にしているので、この読みを足さない (0.36.11 と同じ)。
_GLUED_SEPARATOR_READING = False
_GLUED_SEPARATOR_SEEN = False
_COMMAND_NAME = re.compile(r"[A-Za-z0-9_.@+-]+")
# gh の token と host を決める env (`services/github.py` の `_TOKEN_ENV_VARS` と `_HOST_ENV_VAR`。
# 一致は tests/test_assignment_value_skip.py が確かめる)。この env に読めない値 (検証の env に入れない
# 値: `$(` / backtick / 空白を含む `${...}` / `$VAR` など) を代入したセグメントの gh は、セグメントごと
# 0.29.9 の読みで分解し直す (`extract_candidates_with_separators`)。gh が書き込むアカウントは代入した
# トークンで決まり、hook からは決められない (決められない形は deny しない)。値を飛ばして起動時の env の
# アカウントで照合すると、一致しないときに止め、自動切替 (`gh auth switch`) まで走らせてしまう。
# 0.29.9 はこの gh を、同じセグメントに値に `$(` / backtick がある代入があれば候補にせず
# (`GH_TOKEN=$(gh auth token) gh ...` / `GH_TOKEN=$T X=$(z) gh ...`)、無ければ候補にしていた
# (`GH_TOKEN=$T gh ...`)。どちらも 0.29.9 と同じになる (v0.29.10)。
_GH_IDENTITY_ENV = frozenset(
    {"GH_TOKEN", "GITHUB_TOKEN", "GH_ENTERPRISE_TOKEN", "GITHUB_ENTERPRISE_TOKEN", "GH_HOST"}
)
# セグメントの分解の間に、上の env に読めない値を代入した代入を剥がしたか。
_GH_UNREAD_SEEN = False


def _inner_path_command(word: str) -> bool:
    """値に `$(` / backtick がある代入の語 (空白まで) で、0.29.9 の `_strip_command_path` が basename に
    揃えると置換の中のパス付きコマンドの名前になる形か (v0.29.10)。

    `X=$(/usr/bin/firebase` / ``X=`./bin/gh`` / `X=a$(/x/gh` が当たる。最後の `/` の後ろがコマンド名の
    文字だけで、その `/` が閉じていない `$(` か backtick の中にあるもの。引用符のある語は 0.29.9 も
    basename にしなかった。`/` が置換の外にある語 (`KUBECONFIG=$(pwd)/k.yaml` / `X=~/$(z)`) と、
    置換が語の中で閉じる語 (`X=$(./get-token.sh)`) は、basename がコマンド名にならない
    (`k.yaml` は置換の中のコマンドではなく、`get-token.sh)` はどの CLI にも一致しない) ので当てない
    (0.29.9 の読みを足すと読みが 2 つになり、`cd` を確実とみなす判定 (`core/workdir.py` の
    `sure_chdirs`) が外れる)。
    """
    if "'" in word or '"' in word:
        return False
    slash = word.rfind("/")
    if slash < 0 or not _COMMAND_NAME.fullmatch(word[slash + 1:]):
        return False
    head = word[:slash]
    if head.count("`") % 2:
        return True  # backtick の中 (backtick は入れ子にならない)
    opener = head.rfind("$(")
    return opener >= 0 and ")" not in head[opener + 2:]


# 同じキーの素の参照だけの代入の値 (v0.36.5。`_keeps_launch_value`)。`$KEY` / `${KEY}` / `${KEY:-語}` /
# `${KEY-語}` と、それを 1 組の `"` で包んだ形。既定の語は英数字と `_.,:/@%+=~-` と、名前の頭の文字が続く `$`
# (`$NAME`) だけ (引用符・`\`・backtick・`{`・`}`・`(`・空白を含む語は、展開の閉じの読みが bash と zsh で割れうる
# ので当てない)。1 文字ずつどちらか一方の選択肢にしか当たらない形にしてある (`$NAME` を 1 つの選択肢にすると、
# 閉じの無い長い `$AAAA...` で分け方の数だけ後戻りする)。
_SELF_DEFAULT_WORD = r"(?:[A-Za-z0-9_.,:/@%+=~-]|\$(?=[A-Za-z_]))*"
_SELF_REFERENCE = re.compile(
    r"\$(?P<bare>[A-Za-z_][A-Za-z0-9_]*)"
    r"|\$\{(?P<name>[A-Za-z_][A-Za-z0-9_]*)"
    r"(?:(?P<op>:?-)" + _SELF_DEFAULT_WORD + r")?\}"
)
# コマンド全体の中の、自己参照の代入の語 (`_self_reference_env`)。左辺の名前の前は名前の文字でない。
# 語は空白 (` ` / タブ / 改行)・区切り (`;` `&` `|` `<` `>` `)`)・末尾で終わる (v0.36.5)。自己参照で始まって
# 後ろに文字が続く語 (`K=${K}-x` / `K=$K-x` / `K="$K"x` / `K=${K}${OTHER}`) は、値が起動時の値に文字を足したもの
# なので数えない。`(` は zsh -f が語の続きと読む (`K=$K(x)` の値は `launch(x)`。bash 3.2 は構文エラー)。
# `<(` / `>(` (プロセス置換) は両方のシェルで、`<N-M>` (`<->` を含む数の範囲の glob) は zsh -f で語に続く
# (`K=$K<(x)` の値は `launch/dev/fd/63`)。
# CR・VT・FF・NBSP などは両方のシェルで語の続き (Python の `\s` には入るので使わない。bash 3.2 / zsh -f で実測)。
_SELF_ASSIGNMENT = re.compile(
    r"(?<![A-Za-z0-9_])(?P<key>[A-Za-z_][A-Za-z0-9_]*)=(?P<q>\"?)"
    r"\$(?:(?P=key)(?![A-Za-z0-9_])|\{(?P=key)(?::?-" + _SELF_DEFAULT_WORD + r")?\})(?P=q)"
    r"(?![^ \t\n;&|<>)]|[<>]\(|<[0-9]*-[0-9]*>)"
)
_NAME_RUN = re.compile(r"[A-Za-z0-9_]+")


def _self_reference_env(command: str) -> dict[str, str]:
    """自己参照の代入を、値が hook の env の値のままと読んでよいキーと、その hook の env の値 (v0.36.5)。

    コマンドの中のそのキーの名前 (名前の文字に挟まれていない綴り) が、全部自己参照の代入の語
    (`_SELF_ASSIGNMENT`。1 語に左辺と参照の 2 つ。語の全体がその形のときだけ) の中にあり、hook の env にキーが
    あるものだけを返す。ほかの場所に名前があれば、値を変えうるので返さない
    (`AWS_PROFILE=$(echo q); AWS_PROFILE=$AWS_PROFILE aws ...` の aws は q で走る。前の代入だけのセグメントの
    `$(echo q)` は、0.36.7 までは `core/workdir.py` の `env_changes` が数えていなかった形 (v0.36.8 から数える)。
    `AWS_PROFILE=${AWS_PROFILE}-x X=$(echo q); AWS_PROFILE=$AWS_PROFILE aws ...` の頭の語も自己参照の語に数えないので、
    名前が余って返さない。aws は `<起動時の値>-x` で走る)。
    同じ前置きの前の代入 (`AWS_PROFILE=dev AWS_PROFILE=$AWS_PROFILE aws ...`。bash 3.2 は起動時の値、zsh -f は dev)・
    `export` / `unset` / `read` などの名前もここで外れる。名前は多めに数える側 (引用符の中・heredoc の本文・
    `$AWS_PROFILE` を表示するだけの `echo` も数える。別の名前の一部の `X_AWS_PROFILE` は数えない) で、多く数えると
    0.36.3 と同じ印に戻るだけ。
    """
    words: dict[str, int] = {}
    for m in _SELF_ASSIGNMENT.finditer(command):
        if m.group("key") in os.environ:
            words[m.group("key")] = words.get(m.group("key"), 0) + 1
    if not words:
        return {}
    # 名前の文字の続き (最長) ごとに数える (1 回の走査。キーごとに走査し直さない)
    names = dict.fromkeys(words, 0)
    for m in _NAME_RUN.finditer(command):
        if m.group() in names:
            names[m.group()] += 1
    return {key: os.environ[key] for key, n in words.items() if names[key] == 2 * n}


def _keeps_launch_value(key: str, raw: str, launch_env) -> bool:
    """代入の値 `raw` (引用符を外す前) が同じキーの素の参照だけで、値が `launch_env` の値のままか (v0.36.5)。

    `AWS_PROFILE=${AWS_PROFILE:-dev} aws ...` / `AWS_PROFILE=$AWS_PROFILE aws ...` /
    `AWS_PROFILE="$AWS_PROFILE" aws ...` は、シェルがその時点の `AWS_PROFILE` を代入し直すだけで、値は変わらない
    (bash 3.2 / zsh -f で実測)。値が起動時の値と同じになる条件は形ごとに違う: `$KEY` / `${KEY}` / `${KEY-語}` は
    `launch_env` にキーがあるとき (無ければ空文字か既定の語になる)、`${KEY:-語}` は値が空でないとき。
    `launch_env` は `_self_reference_env` (コマンドのほかの場所で名前を使わないキーだけ) で、None なら全部 False
    (値を読めない代入として印を付ける)。前段のコマンドが値を変えた形 (`source x; KEY=$KEY aws ...`) は、
    `core/workdir.py` の `env_changes` が別に数える (代入の無い `aws ...` と同じ)。違うキーの参照 (`KEY=${OTHER}`)・
    参照の後ろに文字が続く形 (`KEY=${KEY}-x`)・ほかの展開 (`${KEY:+x}` / `${KEY:=x}` / `${KEY#x}` など)・
    単引用符の `'$KEY'` は当たらない。
    """
    if launch_env is None:
        return False
    inner = raw[1:-1] if len(raw) >= 2 and raw[0] == '"' and raw[-1] == '"' else raw
    m = _SELF_REFERENCE.fullmatch(inner)
    if m is None or (m.group("bare") or m.group("name")) != key:
        return False
    launch = launch_env.get(key)
    if m.group("op") == ":-":
        return bool(launch)
    return launch is not None


def _parse_leading_env(
    cmd: str, home: str | None = None, unread: set[str] | None = None, launch_env=None,
    launch_kept: dict[str, str] | None = None,
) -> tuple[str, dict[str, str]]:
    """先頭の `KEY=VALUE` 群を剥がし (残りコマンド, 収集 env dict) を返す。

    剥がし条件:
    - 値の終端は `_assignment_value_end` で求める。値にコマンド置換・backtick・算術展開・空白を
      含むパラメータ展開があっても、値を読まずに飛ばして後ろのコマンドを残す (v0.29.10。
      0.29.9 までは `$(` / backtick で剥がすのをやめ、`X=$(z) aws ...` の aws を候補にしていなかった)
    - 代入だけで後続コマンドが無いケース (`FOO=bar` / `AWS_PROFILE=prod X=1` / `AWS_PROFILE=$(z) X=1`) は、
      先頭の代入から後ろをそのまま返し、収集 env は空、`unread` は呼んだときの状態に戻す (v0.36.8。空コマンド化
      回避)。呼び出し側 (`_normalize_segment_chdir`) はその文字列を basename に揃えない (`_ASSIGNMENT_ONLY_RETURNED`)。
      `core/workdir.py` の `_env_names_changed` は候補の文字列から変えた env の名前を読むので、どの代入の
      名前も落とさない。0.36.7 までは最後の代入 (`X=1`) か、最初に値を飛ばした代入から後ろを返していたので、
      その前の代入 (`AWS_PROFILE=prod X=1; aws ...` の AWS_PROFILE) を後ろの aws への上書きに数えていなかった
      (シェルでは、export 済みの AWS_PROFILE を書き換えた後ろの aws は代入した値で走る)。返した代入の値の置換に
      パスがある形 (`AWS_PROFILE=$(/bin/cat .p)`) は、basename に揃えた `cat .p)` が候補になり、同じく数えていなかった。
      0.36.7 までの候補が置換の中のパス付き CLI を basename で拾っていた形 (`X=1 Y=$(/usr/bin/firebase deploy)`
      の `firebase deploy)`。`_strip_command_path`) は、0.36.7 までの読み (`_ASSIGNMENT_TAIL_READING`) を足して
      候補に残す。その読みの間は 0.36.7 と同じく、最初に値を飛ばした代入から後ろと、それより前の収集 env を返す
    - 区切りで値を終える読み (`_GLUED_SEPARATOR_READING`。v0.36.12) では、値の直後に空白なしで区切りと次の語が続く
      形 (`X=1;aws ...`) も代入だけの行と同じく、先頭の代入から後ろをそのまま返す (呼び出し側が区切りで分け直す)。
      既定の読みでその形の値を読んだら `_GLUED_SEPARATOR_SEEN` を立てる (`extract_candidate_readings` がこの読みを足す)
    収集 env には静的に解決できた値のみ入る (`$VAR` を含む値と、`$(` / backtick を含む値は
    キーごと除外)。検証は hook の env で行う。ただし前に同じキーへの静的な代入があれば、
    その値が残る (`AWS_PROFILE=dev AWS_PROFILE=$(z) aws ...` は dev で照合する。0.29.9 から)。
    同一キーが複数回代入された場合は shell semantics に合わせ最右 (最後) を採用する。
    `home` を渡すと、値の `~` をシェルの代入と同じ規則で展開する (`_expand_assignment_tilde`)。
    シェル自身が行う代入 (wrapper の後ろではない) にだけ渡す。
    `_LEGACY_VALUE_READING` の間は 0.29.9 までと同じく読む。

    `unread` (集合) を渡すと、剥がした代入のうち値を静的に読めなかったもの (収集 env に入れなかった
    代入: `$(` / backtick / `$VAR` / 配列 / 追記 / 要素の代入) のキーを足す (v0.30.3)。後ろに同じキーへの
    静的な代入があれば、そちらが勝つので外す (`AWS_PROFILE=$(z) AWS_PROFILE=dev aws ...` は dev)。
    前の静的な代入の値が収集 env に残るとき (`AWS_PROFILE=dev AWS_PROFILE=$(z) aws ...`) もキーを足す
    (実際の値は後ろの読めない値)。代入だけのセグメントは、呼んだときの状態に戻す (v0.36.8。剥がした代入が
    無い)。値で照合するのではなく、上書きされたことだけを伝える印 (`unread_env_candidates`)。

    `launch_env` (`_self_reference_env` の結果。代入の値を Bash のシェルが展開するときに呼び出し側が渡す) を渡すと、
    値が同じキーの素の参照だけで値が `launch_env` の値のままの代入 (`AWS_PROFILE=${AWS_PROFILE:-dev} aws ...`。
    `_keeps_launch_value`) には印を付けない (v0.36.5)。印を外しもしない (値は前の状態のまま)。None なら全部に印を
    付ける (0.36.3 まで)。

    `launch_kept` (dict) を渡すと、`launch_env` で印を付けなかった代入のキーに、その値 (hook の env の値) を入れる
    (v0.36.11。`sudo AWS_PROFILE=$AWS_PROFILE aws ...` の aws は、Bash のシェルが展開した起動時の値を sudo の引数として
    受け取る。`_normalize_segment_chdir` の sudo の env の記録)。代入だけのセグメントは、呼んだときの状態に戻す。
    同じキーへの静的な代入とは並ばない (`_self_reference_env` は、ほかの場所に名前があるキーを返さない)。
    """
    global _LEGACY_VALUE_SEEN, _GH_UNREAD_SEEN, _ASSIGNMENT_TAIL_SEEN, _ASSIGNMENT_ONLY_RETURNED, _GLUED_SEPARATOR_SEEN
    _ASSIGNMENT_ONLY_RETURNED = False
    collected: dict[str, str] = {}
    # 代入だけのセグメントで返す、先頭の代入から後ろの文字列と、呼んだときの `unread` / `launch_kept` (v0.36.8)
    origin = cmd
    unread_at_origin = set(unread) if unread is not None else set()
    launch_kept_at_origin = dict(launch_kept) if launch_kept is not None else {}
    # 最初に値を飛ばした (0.29.9 が剥がすのをやめた) 代入から後ろの文字列と、その前までに集めた env と `unread`
    # (0.36.7 までの読み (`_ASSIGNMENT_TAIL_READING`) が返す)
    first_dynamic = None
    unread_at_first_dynamic: set[str] = set()
    while True:
        m = _ASSIGNMENT_HEAD.match(cmd)
        if not m:
            return cmd, collected
        # 配列の値 `(...)` は閉じ `)` の直後が空白のときだけ配列として剥がす。閉じの直後に語の
        # 断片が続く形 (`a=(x)y` / `a=(x)""`) や閉じない形 (`a=(1 2 aws ...`) は、0.29.1 までと
        # 同じく普通の値として読む (配列の経路だけにすると剥がすのをやめ、
        # `a=(x)y aws s3 rm ...` の aws を検証しなくなる。bash 3.2 では aws は走る)。
        end = None
        dynamic = False
        if cmd.startswith("(", m.end()):
            end = _array_value_end(cmd, m.end())
            if end is not None and cmd[end:end + 1] not in (" ", "\t"):
                end = None
        if end is None:
            legacy_end = _scan_value_end(cmd, m.end())
            if _LEGACY_VALUE_READING:
                if legacy_end is None:
                    return cmd, collected
                end = legacy_end
            else:
                end = _assignment_value_end(cmd, m.end())
                # 値に `$(` / backtick がある (0.29.9 が剥がすのをやめた) 代入。値は集めない。
                dynamic = legacy_end is None
                if dynamic and first_dynamic is None:
                    first_dynamic = (cmd, dict(collected))
                    if unread is not None:
                        unread_at_first_dynamic = set(unread)
                if dynamic:
                    if _inner_path_command(cmd.split(None, 1)[0]):
                        _LEGACY_VALUE_SEEN = True
                elif legacy_end != end:
                    # 空白を含むパラメータ展開 (`X=${Y:- aws s3 rm x} ...`)。0.29.9 は展開の中の空白で
                    # 値を終え、展開の中の語から読み直していた。wrapper の後ろの代入の形の引数は bash が
                    # 展開の結果を語に分けるので、その語が走ることがある (`env X=${Y:- aws s3 rm x} gh ...`
                    # は bash で aws が走る)。
                    _LEGACY_VALUE_SEEN = True
        if _assignment_value_end(cmd, m.end(), glued=True) < end:
            # 値の中に、空白なしで次の語を続けた区切りがある (`X=1;aws ...`)。区切りで値を終える読みを足す (v0.36.12。
            # その読みの中では値を区切りで終えているので当たらない)
            _GLUED_SEPARATOR_SEEN = True
        rest = cmd[end:]
        if not rest:
            # 代入だけ (コマンド語が無い)。`AWS_PROFILE=prod X=1; aws ...` / `AWS_PROFILE=$(z) X=1; aws ...` の
            # AWS_PROFILE は export 済みなら後ろの aws に効く。最後の代入 (`X=1`) や値を飛ばした代入から後ろだけを
            # 返すと、`core/workdir.py` の `_env_names_changed` がその前の代入を変えた名前に数えず、hook の env の
            # AWS_PROFILE をディレクトリ単位の固定として通してしまう (0.36.7 まで)。先頭の代入から後ろを返し、
            # 呼び出し側は basename に揃えない (`_ASSIGNMENT_ONLY_RETURNED`)。
            # 0.36.7 までの候補 (最初に値を飛ばした代入から後ろ) の先頭の語を `_strip_command_path` が basename に
            # 揃えていた形 (置換の中のパス付き CLI) は、0.36.7 までの読みを足して候補に残す (docstring)。値を飛ばした
            # 代入が無い行の 0.36.7 の候補 (最後の代入) は、`NAME=` の形なら揃わない (値を `_scan_value_end` で読めるので、
            # `_strip_command_path` がそのまま返す)。追記・要素の代入 (`X+=/x/gh` / `a[1]=/x/aws`) は 0.36.7 が値の
            # basename (`gh` / `aws`) に揃えて CLI の候補にしていたが、シェルはその CLI を走らせないので残さない。
            if first_dynamic is not None and _strip_command_path(first_dynamic[0]) != first_dynamic[0]:
                if _ASSIGNMENT_TAIL_READING:
                    if unread is not None:
                        unread.clear()
                        unread.update(unread_at_first_dynamic)
                    return first_dynamic
                _ASSIGNMENT_TAIL_SEEN = True
            if unread is not None:
                unread.clear()
                unread.update(unread_at_origin)
            if launch_kept is not None:
                launch_kept.clear()
                launch_kept.update(launch_kept_at_origin)
            _ASSIGNMENT_ONLY_RETURNED = True
            return origin, {}
        if rest[0] not in " \t":
            if _GLUED_SEPARATOR_READING and _glued_separator_at(cmd, end):
                # 区切りで値を終える読み (v0.36.12) で、値の直後が区切り (`X=1;aws ...`)。シェルは区切りの前までを
                # 代入だけの段にする。上の代入だけの行と同じく先頭の代入から後ろを返し、呼び出し側
                # (`_segment_candidates_once`) が区切りで分け直す (`X=1` の段と `aws ...` の段)
                if unread is not None:
                    unread.clear()
                    unread.update(unread_at_origin)
                if launch_kept is not None:
                    launch_kept.clear()
                    launch_kept.update(launch_kept_at_origin)
                _ASSIGNMENT_ONLY_RETURNED = True
                return origin, {}
            return cmd, collected
        key = m.group(1)
        # 配列の代入 (`a=(1 2)`)・追記 (`a+=x`)・要素の代入 (`a[1]=x`) は剥がすが、値は集めない
        # (静的な文字列の値として検証に渡せない)。0.29.1 までは剥がさず、`a=(1 2) aws ...` /
        # `a+=(x) aws ...` の aws を検証していなかった (bash 3.2 / zsh とも aws は走る)。
        plain = not m.group(2) and not m.group(3) and not cmd.startswith("(", m.end()) and not dynamic
        written = cmd[m.end():end]
        raw = written
        if plain and home is not None:
            raw = _expand_assignment_tilde(raw, home)
        value = _unquote_env_value(raw) if plain else None
        if value is None and key in _GH_IDENTITY_ENV:
            _GH_UNREAD_SEEN = True
        if value is not None:
            # 同一キーの重複代入は shell と同じく最右 (最後) の値が勝つ。
            # `AWS_PROFILE=dev AWS_PROFILE=prod aws ...` は prod で実行されるため、
            # setdefault (最初優先) だと実行時と異なる profile で検証が通りうる。
            collected[key] = value
            if unread is not None:
                unread.discard(key)
        elif unread is not None:
            if not (plain and _keeps_launch_value(key, written, launch_env)):
                unread.add(key)
            elif launch_kept is not None:
                launch_kept[key] = launch_env[key]
        cmd = rest.lstrip()


def strip_leading_env(cmd: str) -> str:
    """先頭の `KEY=VALUE` 形式の環境変数割当を順次剥がす (収集 env は捨てる)。"""
    return _parse_leading_env(cmd)[0]


# どの環境変数を変えたか決められない印 (`core/workdir.py` の `ANY_ENV` はこの値)。`unread_env_candidates` の結果では、
# option の無い `env` の引数に名前=値と読めない語がある候補に付く (v0.36.10。`_skip_unreadable_env_operands`)。
UNKNOWN_ENV = "*"
# option の無い `env` の引数で、名前=値と読めない語を作る文字 (v0.36.10)。代入として剥がせない語 (`_parse_leading_env`
# が読まない語) にあれば、env が受け取る語はシェルの展開の結果で決まる (`$(cat .env | xargs)` / `` `cat .env` `` /
# `$V` / `"$V"` / `${N}=x` / `"AWS_PROFILE=$P"`)。env は受け取った語のうち `名前=値` の形を代入に読み、最初のそうでない
# 語をコマンドとして起動するので、後ろの CLI は展開した値で走る (bash 3.2 / zsh -f で、偽の aws が `.env` の値を
# 受け取ることを実測)。単引用符の中の `$` も数える (多めに数える側)。glob と brace 展開 (`*` `?` `[` `{`) と、
# 展開の無い引用符付きの代入 (`'AWS_PROFILE=prod'`) は数えない (README の守らない範囲)。
_ENV_UNREADABLE_CHARS = "$`"
# `_normalize_segment_chdir` の 1 回の呼び出しで、上の語を飛ばしたか (`_segment_candidates_once` が呼び出しの前に
# 下ろして、後で読む)。
_ENV_OPERANDS_SKIPPED = False
# 上の語を飛ばす読みか。`_segment_candidates` が、飛ばした結果に CLI でない候補が出たセグメントを読み直す間と、
# `extract_candidate_readings` が 0.36.9 の読みを取り直す間だけ False。
_ENV_OPERAND_SKIP = True
# 分解の間に、上の語を飛ばしたか (`extract_candidate_readings` が 0.36.9 の読みを足す印。v0.36.10)。
_ENV_OPERANDS_USED = False
# 語の頭のリダイレクト (`2>$LOG` / `>"$OUT"` / `<<<"$x"` / `&>$L`。`core/workdir.py` の `_REDIRECT_WORD` が当たる語の頭と
# 同じ)。env の引数ではなく、次のラウンドの `_strip_leading_syntax` が剥がす (v0.36.10)。
_REDIRECT_WORD_HEAD = re.compile(r"[0-9]*[<>]|&>")
# 上の語のうち、語全体を 1 組の引用符で包んだ代入の形 (`"PATH=$PATH"` / `'A=$x'` / `$'A=1'`。v0.36.13)。名前は文字どおりで、
# 値は引用符の中で閉じる (語の分割で別の代入を生まない) ので、env が変える名前はこの名前だけと決まる。二重引用符の中でも語を
# 分ける展開 (`"A=${arr[@]}"` / `"A=$@"` / zsh の `"A=${=x}"` / `"A=${(s: :)x}"`。bash 3.2 と zsh -f で実測) を除くため、
# 二重引用符の値は `@` を含まず、`$` の直後が名前の頭・`(`・`{` + 名前の頭の形だけにする (それ以外は名前を読めない語のまま)
_QUOTED_ENV_ASSIGNMENT = re.compile(
    r"""^(?:"([A-Za-z_][A-Za-z0-9_]*)=(?:[^"\\$@]|\\.|\$(?=[A-Za-z_(]|\{[A-Za-z_]))*\""""
    r"""|'([A-Za-z_][A-Za-z0-9_]*)=[^']*'"""
    r"""|\$'([A-Za-z_][A-Za-z0-9_]*)=(?:[^'\\]|\\.)*')$"""
)


def _unreadable_env_operand_rest(cmd: str) -> str | None:
    """`cmd` の頭の語が env の名前=値と読めない引数 (`_ENV_UNREADABLE_CHARS`) なら、その後ろ (無ければ空文字)。

    0.36.9 の候補は、飛ばすかどうかによらず `extract_candidate_readings` が飛ばさない読み (0.36.9 の読み) を並べて
    残す。次の語は、飛ばすと名前を読める形に印を付けたり、走らない CLI を候補にしたりする (締める側に誤る) ので、
    `$` か backtick があっても飛ばさない (v0.36.10):
    - 代入の形の語 (`X=$(cmd)`)。代入かどうかは `_parse_leading_env` が決める (0.29.9 の読みはその関数が値に `$(` の
      ある代入で止まる)。飛ばすと `env X=$(/bin/date +%s) aws ...` の aws に印が付き、固定の世界で止まる
    - 語の頭のリダイレクト (`env FOO=1 2>$LOG aws ...`)。次のラウンドの `_strip_leading_syntax` が剥がす
    - パス付きのコマンドの語 (`_strip_command_path` が basename に揃える語。`env $D/aws gcloud ...` /
      `env $D/sudo aws ...`)。env はこの語をコマンドとして起動する (`gcloud` は aws の引数、sudo は env を scrub する)。
      飛ばすと走らない CLI を候補にし、前の代入の値を sudo の後ろの CLI の照合に使う。置換の中のパス付きコマンド
      (`$(/usr/bin/firebase deploy)`。`_inner_path_command`) は飛ばす (置換の中の CLI と後ろの CLI の両方が走る。
      前者は 0.36.9 の読みが候補にする)
    """
    if _ASSIGNMENT_HEAD.match(cmd):
        return None
    end = _shell_word_end(cmd)
    word = cmd[:end]
    if not any(c in word for c in _ENV_UNREADABLE_CHARS) or _REDIRECT_WORD_HEAD.match(word):
        return None
    if _strip_command_path(cmd) != cmd and not _inner_path_command(word.split(None, 1)[0]):
        return None
    return cmd[end:].lstrip()


def _skip_unreadable_env_operands(
    cmd: str, env: dict[str, str], home: str | None, unread: set[str], launch_env,
    launch_kept: dict[str, str] | None = None,
) -> tuple[str, dict[str, str], frozenset[str] | None]:
    """option の無い `env` の引数 (`cmd`。前の代入は `_parse_leading_env` が剥がした後) の、名前=値と読めない語を
    飛ばした (残りコマンド, 収集 env) を返す (v0.36.10)。

    `env $(cat .env | xargs) aws s3 rm ...` は、0.36.8 までは `$(cat .env | xargs) aws ...` が候補になり、どの CLI にも
    一致しなかった (検証されず、期待値の照合も固定の判定も無かった)。実際の aws は `.env` の値で走る。読めない語と、
    その間の代入 (`env $(cat .env) FOO=1 aws ...`。`_parse_leading_env` で集める) を飛ばし、`unread` に
    `UNKNOWN_ENV` を足す (どの環境変数を変えたか決められない。固定の判定 (`core/dispatcher.py` の `_pinned`) は、
    どの service も固定とみなさない。期待値を登録した service は、hook の env と読めた代入で照合する。値を読めない
    前置きの代入 (`AWS_PROFILE=$(cmd) aws ...`) と同じ)。飛ばした結果が gh 以外の CLI の呼び出しでない形
    (`env $(cat .env) cd sub` / `env $(x) node a.js` / 後ろにコマンドの語が無い `env $(cat .env)` /
    `env $(cat .env) FOO=1` / gh の `env $(cat .env) gh pr create`) は、`_segment_candidates` が `_ENV_OPERANDS_SKIPPED`
    を見て飛ばさずに読み直す (`_note_skipped_env_operands`。外部プログラムとして走る `cd` を移動と読む候補などを
    増やさない。gh は展開の結果が token / host の env を決めうるので照合しない)。
    飛ばした読みは、0.36.9 の読み (飛ばさない読み) と並べて使う (`_ENV_OPERANDS_USED`。`extract_candidate_readings`)。

    3 つ目は、飛ばした語がどれも語全体を引用符で包んだ代入の形 (`_QUOTED_ENV_ASSIGNMENT`。`env "PATH=$PATH" aws ...`)
    のとき、その名前の集合 (v0.36.13)。それ以外 (飛ばしていない・名前を読めない語がある) は None。sudo の env の記録
    (`_normalize_segment_chdir`) は、None でなければ `UNKNOWN_ENV` の代わりにこの名前に印を付ける (同じ名前の静的な代入の
    値は記録で印の後ろに重なるので、値を読めない代入と同じく静的な値が残る)。`unread` には 0.36.11 と同じく
    `UNKNOWN_ENV` だけを足す (固定の判定は変えない)。`launch_kept` は
    `_parse_leading_env` と同じ (飛ばした語の後ろの自己参照の代入 `env "PATH=$PATH" AWS_PROFILE=$AWS_PROFILE aws ...` の値)。
    """
    global _ENV_OPERANDS_SKIPPED, _ENV_OPERANDS_USED
    if not _ENV_OPERAND_SKIP:
        return cmd, env, None
    rest = _unreadable_env_operand_rest(cmd)
    if rest is None:
        return cmd, env, None
    merged = dict(env)
    named: set[str] | None = set()
    while rest is not None:
        m = _QUOTED_ENV_ASSIGNMENT.match(cmd[:_shell_word_end(cmd)])
        if m is None:
            named = None
        elif named is not None:
            named.add(m.group(1) or m.group(2) or m.group(3))
        # 後ろの同じ名前の静的な代入 (`more`) は、記録で印の後ろに重なるので勝つ (`_normalize_segment_chdir`)
        cmd, more = _parse_leading_env(rest, home, unread, launch_env, launch_kept)
        merged.update(more)
        rest = _unreadable_env_operand_rest(cmd)
    unread.add(UNKNOWN_ENV)
    _ENV_OPERANDS_SKIPPED = _ENV_OPERANDS_USED = True
    return cmd, merged, (None if named is None else frozenset(named))


def _tokens(cmd: str) -> list[str]:
    return cmd.split()


def _has_double_dash_word(rest: str, fallback: list[str]) -> bool:
    """`rest` のシェルの語に `--` があるか。

    語は context option の走査 (`cli_options.find_context_options`) と同じ `shlex.split` で分ける。シェルは
    `'--'` / `\\--` を `--` として渡し、`"a -- b"` は 1 語として渡すので、空白で分けた語では両方を誤る。
    引用符が閉じず語に分けられないときは、空白で分けた語 (`fallback`) で見る。
    """
    try:
        return "--" in shlex.split(rest)
    except ValueError:
        return "--" in fallback


def _drop_tokens(cmd: str, n: int) -> str:
    remaining = cmd.lstrip()
    for _ in range(n):
        m = re.match(r"^\S+\s*", remaining)
        if not m:
            return ""
        remaining = remaining[m.end():]
    return remaining.lstrip()


# option の**値**を 1 トークンとして取るための matcher。クォートされた値
# (`sudo -p 'my prompt'` / `npx -c 'gh pr create'`) は空白を含むので `\S+` では
# 途中で切れてしまい、残りが候補の先頭に混ざってコマンドを見失う。
_VALUE_TOKEN_RE = re.compile(r"^('[^']*'|\"[^\"]*\"|\S+)")
# シェルの 1 「語」。`--call='gh pr create'` のようにクォート部分に空白を含む語を
# 1 トークンとして取る (`\S+` だと `--call='gh` で切れる)。
_WORD_TOKEN_RE = re.compile(r"""^((?:[^\s'"]|'[^']*'|"[^"]*")+)""")


def _parse_wrapper_flags(rest: str, wrapper: str) -> tuple[list[tuple[str, str | None]], str]:
    """wrapper の flag 領域を 1 回だけ解析し `(flags, 残りの文字列)` を返す。

    `flags` は `[(option 名, 値 or None), ...]`。**この関数が flag 消費の唯一の実装**で、
    「剥がす」「特定 flag があるか」「その値は何か」「終端 option か」の 4 用途が
    すべてここを通る。用途ごとに走査を書くと消費規則が食い違い、実際に
    `timeout -vk 1 5 cmd` の `-k` の値を取り逃してコマンドを見失っていた (R7 A)。

    消費規則:

    - `--` は POSIX の flag 終端。それ以降は解析しない
    - `--key=value` / `-x=value` は 1 トークンに値が埋まっている
    - **短縮 option の連結** (`-vk` = `-v -k`) を分解する。POSIX/GNU の慣行どおり、
      連結の途中で値を取る option に当たったら**それ以降の文字が値**になり
      (`-k1` の `1`)、文字が尽きていれば**次のトークンが値**になる
      (`-vk 1` の `1`)。GNU の「long option の必須引数は短縮形でも必須」に対応
    - optional 引数 (`--key[=value]`) の bare 形は次のトークンを消費しない
    - 未知の option は値を取らない (bool) と見なす
    """
    with_value = _WRAPPER_FLAGS_WITH_VALUE.get(wrapper, set())
    optional = _WRAPPER_FLAGS_OPTIONAL_VALUE.get(wrapper, set())
    flags: list[tuple[str, str | None]] = []
    s = rest.lstrip()
    while s:
        m = _WORD_TOKEN_RE.match(s)
        if not m:
            break
        tok = m.group(1)
        if tok == "--":
            return flags, s[m.end():].lstrip()
        if tok == "-" or not tok.startswith("-"):
            break
        s = s[m.end():].lstrip()
        name, eq, embedded = tok.partition("=")
        if eq:
            flags.append((name, embedded))
            continue
        if tok.startswith("--"):
            if tok in with_value and tok not in optional:
                m2 = _VALUE_TOKEN_RE.match(s)
                if m2:
                    flags.append((tok, m2.group(1)))
                    s = s[m2.end():].lstrip()
                else:
                    flags.append((tok, None))
            else:
                flags.append((tok, None))
            continue
        # 短縮 option の連結を 1 文字ずつ分解する。
        letters = tok[1:]
        k = 0
        while k < len(letters):
            short = "-" + letters[k]
            tail = letters[k + 1:]
            if short in with_value:
                if tail:
                    flags.append((short, tail))
                else:
                    m2 = _VALUE_TOKEN_RE.match(s)
                    if m2:
                        flags.append((short, m2.group(1)))
                        s = s[m2.end():].lstrip()
                    else:
                        flags.append((short, None))
                break  # 以降の文字は値として消費済み
            if short in optional:
                # optional は引っ付け形でのみ値を取る (bare は次を消費しない)。
                flags.append((short, tail or None))
                break
            flags.append((short, None))
            k += 1
    return flags, s


def _drop_wrapper_flags(cmd: str, wrapper: str, skip_arg_like: bool = True) -> str:
    """wrapper 直後の flag 領域を剥がし、コマンド本体の先頭を返す。

    消費規則は `_parse_wrapper_flags` に一本化。最後に `skip_arg_like` が真なら
    **コマンド名ではありえない引数トークン** (純粋な数値 + 任意の時間単位) を
    読み飛ばす。未登録の値付き flag があっても値が数値ならコマンド本体に到達できる
    安全網で、これがあるので一次情報を取れない wrapper (`watch` 等) の flag 表を
    空にできる。位置引数を持つ `timeout` だけは自前の DURATION 処理と衝突するため
    無効にする。
    """
    _flags, s = _parse_wrapper_flags(cmd, wrapper)
    if skip_arg_like:
        while s:
            m = _WORD_TOKEN_RE.match(s)
            if not m or not _ARG_LIKE_RE.match(m.group(1)):
                break
            s = s[m.end():].lstrip()
    return s


# GNU coreutils `timeout` が受理する DURATION。
#
# 「浮動小数点数 + 任意の接尾辞」だが、**strtod が受理する = timeout が受理する
# ではない**。timeout.c の `parse_duration()` は strtod の上に独自の検証を重ねる:
#
#   1. strtod で解釈できること (ERANGE = 桁溢れは許容)
#   2. `! (0 <= duration)` で弾く → **NaN と負値は拒否**
#      (NaN との比較は常に偽なので `0 <= nan` が偽になり拒否される)
#   3. 数値の後に残ってよい文字は **1 文字だけ**
#   4. その 1 文字は `apply_suffix()` の switch にある `s` `m` `h` `d` のみ
#      (**小文字のみ**。`30S` は拒否される)
#
# 受理しすぎると「実行されないコマンド」で誤 deny (R7 C)、受理し損ねると wrapper を
# 剥がせず検証が消える (R4 A)。**両方向にリスクがある**ので、strtod 文法ではなく
# timeout の受理規則そのものを実装する。
_C_DOUBLE_RE = re.compile(
    r"""^[+-]?(?:
          inf(?:inity)?
        | nan(?:\([0-9A-Za-z_]*\))?
        | 0[xX](?:[0-9a-fA-F]+(?:\.[0-9a-fA-F]*)?|\.[0-9a-fA-F]+)(?:[pP][+-]?[0-9]+)?
        | (?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?
    )$""",
    re.VERBOSE | re.IGNORECASE,
)
_TIMEOUT_SUFFIXES = "smhd"


def _parse_c_double(text: str) -> float | None:
    """C の strtod と同じ文法で解釈して値を返す (解釈できなければ None)。"""
    if not _C_DOUBLE_RE.match(text):
        return None
    try:
        if "x" in text.lower():
            return float.fromhex(text)
        return float(text)
    except (ValueError, OverflowError):
        return None


def _is_timeout_duration(token: str) -> bool:
    """`timeout` が DURATION として受理する形かどうか。"""
    if not token:
        return False
    candidates = [token]
    if len(token) > 1 and token[-1] in _TIMEOUT_SUFFIXES:
        candidates.append(token[:-1])
    for body in candidates:
        value = _parse_c_double(body)
        if value is None:
            continue
        # timeout.c: `! (0 <= duration)` が NaN と負値を弾く。
        return 0 <= value
    return False


def _drop_timeout_duration(rest: str) -> str | None:
    """`timeout` のフラグを剥がした後に残る位置引数 DURATION を消費する。

    `timeout 30 gh pr create` → `gh pr create`。DURATION の形をしていない
    (= 文書化された呼び出し形ではない) ときは None を返して wrapper 自体を
    剥がさない — 誤って本体トークンを食うより、従来どおり不透明なセグメントとして
    検証をスキップする方が安全側 (lenient)。
    """
    m = re.match(r"^(\S+)", rest)
    if not m or not _is_timeout_duration(m.group(1)):
        return None
    return rest[m.end():].lstrip()


def _has_flag(rest: str, wrapper: str, names) -> bool:
    """wrapper の flag 領域に `names` のいずれかがあるか (消費規則は共有)。"""
    flags, _rest = _parse_wrapper_flags(rest, wrapper)
    return any(name in names for name, _value in flags)


def _flag_argument(rest: str, wrapper: str, names) -> str | None:
    """wrapper の flag 領域から `names` のいずれかの**値**を取り出す (消費規則は共有)。"""
    flags, _rest = _parse_wrapper_flags(rest, wrapper)
    for name, value in flags:
        if name in names:
            return value
    return None


def _unquote_shell_command(text: str) -> str:
    """シェルコマンド文字列として渡された引数のクォートを 1 枚剥がす。

    `watch 'gh pr create'` の引数は `sh -c` に渡る**コマンド文字列**なので、
    クォートを剥がして中身を解析対象にする。単一のクォート塊でないとき
    (`watch -n 5 kubectl get pods` のような素の引数列) はそのまま返す。
    """
    stripped = text.strip()
    if len(stripped) >= 2 and stripped[0] == stripped[-1] and stripped[0] in "'\"":
        inner = stripped[1:-1]
        if stripped[0] not in inner:
            return inner
    return text


def _shell_command_argument(rest: str, wrapper: str) -> str | None:
    """wrapper がシェル経由で実行する場合の「コマンド文字列」を返す (無ければ None)。"""
    spec = _WRAPPER_SHELL_EXEC.get(wrapper)
    if spec is None:
        return None
    kind, names = spec
    if kind == "shell_trailing":
        # `--exec` が付いていれば直接 exec なのでシェル解釈しない。
        if _has_flag(rest, wrapper, names):
            return None
        return _unquote_shell_command(_drop_wrapper_flags(rest, wrapper))
    if kind == "shell_flag":
        if not _has_flag(rest, wrapper, names):
            return None
        return _unquote_shell_command(_drop_wrapper_flags(rest, wrapper))
    if kind == "shell_value":
        value = _flag_argument(rest, wrapper, names)
        if value is None:
            return None
        shell_cmd = _unquote_shell_command(value)
        # `npx -c '<cmd>' <positional>` の positional は npm では package spec 扱いで
        # 実行されない**はず**だが、その意味論まで裏が取れていない。取りこぼしで
        # 検証が消えるより過剰検証側が安全なので、**両方**を候補として返す
        # (改行はトップレベルの区切りなので extract_candidates が再分割する)。
        remainder = _drop_wrapper_flags(rest, wrapper)
        if remainder:
            return f"{shell_cmd}\n{remainder}"
        return shell_cmd
    return None


def _wrapper_terminates(rest: str, wrapper: str) -> bool:
    """wrapper の flag 領域に「表示して終了する」option があれば True。

    True のとき wrapper を剥がさないので、セグメントは不透明なまま残り検証されない
    (= 実行されないコマンドで deny しない)。効果は wrapper が包む引数列に限定され、
    `watch --help; gh pr create` のように**別セグメント**として続くコマンドは
    セグメント分割が先に走るため従来どおり検証される。消費規則は共有パーサ。
    """
    terminating = _TERMINATING_FLAGS | _WRAPPER_EXTRA_TERMINATING.get(wrapper, frozenset())
    flags, _rest = _parse_wrapper_flags(rest, wrapper)
    return any(name in terminating for name, _value in flags)


def _command_is_query(rest: str) -> bool:
    """`command -v` / `command -V` (存在確認クエリ) なら True。

    `man 1 bash` の逐語: `command [-pVv] command [arg ...]` /「If either the -V or
    -v option is supplied, a description of command is printed」。つまり `-v` /
    `-V` 付きの `command` は後続 CLI を**実行しない**ので、wrapper として剥がして
    しまうと `command -v gh` が `gh` 単体の候補になり、単なる存在確認で
    アカウント検証が走って誤 deny される。連結形 (`-pv`) も共有パーサが分解する。
    """
    flags, _rest = _parse_wrapper_flags(rest, "command")
    return any(name in ("-v", "-V") for name, _value in flags)


def _strip_one_wrapper(cmd: str) -> str | None:
    return _strip_one_wrapper_kind(cmd)[0]


def _strip_one_wrapper_kind(cmd: str) -> tuple[str | None, bool]:
    """wrapper を 1 つ剥がした形と、剥がした中身がシェル経由 wrapper の引数
    (`_shell_command_argument` の経路) かを返す。剥がせなければ (None, False)。"""
    toks = _tokens(cmd)
    if not toks:
        return None, False

    if len(toks) >= 3 and (toks[0], toks[1], toks[2]) in _WRAPPERS_THREE:
        return _drop_tokens(cmd, 3), False

    if len(toks) >= 2 and (toks[0], toks[1]) in _WRAPPERS_TOOL_ARGS:
        # `mise exec node@20 aws-cli@2 -- aws ...`: `--` までの語は tool の指定。option があれば剥がさない
        for k in range(2, len(toks)):
            if toks[k] == "--":
                return _drop_tokens(cmd, k + 1), False
            if toks[k].startswith("-"):
                break
        return None, False

    if len(toks) >= 2 and (toks[0], toks[1]) in _WRAPPERS_TWO:
        pair = (toks[0], toks[1])
        if pair in _WRAPPERS_TAKE_LATER_OPTIONS:
            lead = _LEADING_QUOTING if pair in _WRAPPERS_TAKE_LATER_QUOTED_OPTIONS else ""
            if any(tok.lstrip(lead).startswith("-") for tok in toks[2:]):
                return None, False
        if pair in _WRAPPERS_NAME_WITHOUT_ASSIGNMENT and len(toks) > 2 and "=" in toks[2]:
            return None, False
        return _drop_tokens(cmd, 2), False

    if toks[0] in _WRAPPERS_ALIAS:
        return _drop_tokens(cmd, 1), False

    if len(toks) >= 2 and toks[0] in _BIN_RUNNERS and toks[1] in _BIN_RUNNER_NAMES:
        if toks[0] in _BIN_RUNNERS_REWRITE_DOUBLE_DASH and _has_double_dash_word(
            _drop_tokens(cmd, 2), toks[2:]
        ):
            return None, False
        return _drop_tokens(cmd, 1), False

    t0 = toks[0]

    if t0 == "env":
        if len(toks) < 2:
            return None, False
        if toks[1].startswith("-"):
            return None, False
        return _drop_tokens(cmd, 1), False

    if t0 in _WRAPPERS_SINGLE:
        rest = _drop_tokens(cmd, 1)
        if t0 == "command" and _command_is_query(rest):
            return None, False
        # `--help` / `--version` 付きは後続を実行しないので剥がさない。
        if _wrapper_terminates(rest, t0):
            return None, False
        # シェル経由で実行する wrapper は、引数をコマンド**文字列**として解釈する。
        shell_cmd = _shell_command_argument(rest, t0)
        if shell_cmd is not None:
            return shell_cmd, True
        # timeout は位置引数 DURATION を自前で消費するので、汎用の
        # arg-like 読み飛ばしを無効にする (有効だと DURATION まで食われ、
        # _drop_timeout_duration がコマンド名を DURATION と誤判定して剥がしを諦める)。
        rest = _drop_wrapper_flags(rest, t0, skip_arg_like=(t0 != "timeout"))
        if t0 == "timeout":
            return _drop_timeout_duration(rest), False
        return rest, False

    return None, False


# sudo が `-E` 無しに継承環境を scrub しないことを示す preserve-env フラグ群。
# `_WRAPPER_FLAGS_WITH_VALUE["sudo"]` には含まれない (値を取らない bool 扱いの
# `-E` / `--preserve-env`、および `--preserve-env=LIST` の = 形式)。
_SUDO_PRESERVE_ENV_FLAGS = {"-E", "--preserve-env"}


def _sudo_preserves_env(cmd_after_sudo: str, whole_env: bool = False) -> bool:
    """`sudo` 直後のフラグ列に preserve-env 指定があるかを判定する。

    `sudo` は `-E` / `--preserve-env` / `--preserve-env=LIST` が無いと継承環境を
    scrub する。これらが**コマンド本体に到達する前** (= flag 領域内) に現れた場合
    のみ True を返す。`--` 単独トークン (POSIX flag 終端) または非 `-` トークン
    (コマンド本体の開始) が現れた時点で flag 領域は終わる。

    `--preserve-env=LIST` は指定リストのみ保持する形式だが、リスト解析や sudoers の
    env_keep/env_reset まで静的には不可知なので、preserve 指定があれば「pre-sudo
    env を伝播してよい」と保守的に判断する (= scrub による誤 allow を防ぐのが目的で、
    保持しすぎ方向は誤 deny を増やさない安全側)。

    `whole_env` が真なら、`--preserve-env=LIST` は保持に数えない (LIST の外の変数は scrub される。sudo(8))。
    自己参照の代入の印を外すかの判定 (`_normalize_segment_chdir` の `scrubbed`) で使う: そこでは保持と読むと
    印が外れる側なので、向きが収集 env の伝播と逆になる (v0.36.5。LIST の中身は読まない)。
    """
    s = cmd_after_sudo.lstrip()
    while s:
        m = _WORD_TOKEN_RE.match(s)
        if not m:
            break
        tok = m.group(1)
        if tok == "--":
            return False
        if not tok.startswith("-"):
            return False
        if tok in _SUDO_PRESERVE_ENV_FLAGS:
            return True
        # `--preserve-env=AWS_PROFILE` のような = 形式 (`whole_env` では保持に数えず、下の `=` の形として読み飛ばす)。
        if tok.startswith("--preserve-env=") and not whole_env:
            return True
        # 値を取るフラグ (`-u deploy` 等) は次トークンが値なのでまとめて skip。
        # そうしないと値トークン (例: `-u -E`... は通常無いが) を誤って flag と
        # 解釈しうる。`_drop_wrapper_flags` と同じ消費規則に合わせる。
        if "=" in tok:
            s = s[m.end():].lstrip()
            continue
        if tok in _WRAPPER_FLAGS_WITH_VALUE.get("sudo", set()):
            s = s[m.end():].lstrip()
            m2 = re.match(r"^(\S+)", s)
            if m2:
                s = s[m2.end():].lstrip()
            continue
        s = s[m.end():].lstrip()
    return False


def _sudo_kept_env(cmd_after_sudo: str) -> frozenset[str] | None:
    """`sudo` が後ろのコマンドに残す、起動時の env の名前 (v0.36.11)。None なら env をそのまま残す。

    `-E` / `--preserve-env` (値の無い形) があれば None。無ければ sudo は env を消す (sudoers の env_reset。sudo(8))。
    `--preserve-env=LIST` は LIST の名前だけを残す (何度書いても和)。sudoers の env_keep が残す名前は読めないので
    数えない (消える側に倒す)。flag 領域の読みは `_parse_wrapper_flags` (剥がしと同じ消費規則。束ねた `-nE` も `-E`
    と読む。`-uE` の `E` は `-u` の値)。LIST は引用符を外して `,` で分けた語をそのまま名前にする。展開のある要素
    (`--preserve-env=$KEYS` の `$KEYS`) は hook の env のどの名前とも一致しないので、何も残さない (消える側)。

    `_sudo_preserves_env` (pre-sudo の収集 env を verify に渡すか) とは別の読み: あちらは `--preserve-env=LIST` を
    保持に倒し、束ねた `-nE` を scrub に倒す (どちらも verify に渡す env は変えない)。こちらはディレクトリ単位の固定の
    判定 (`core/dispatcher.py` の `_pinned`) で、CLI が見る env を作るのに使う。
    """
    flags, _rest = _parse_wrapper_flags(cmd_after_sudo, "sudo")
    kept: set[str] = set()
    for name, value in flags:
        if name == "-E" or (name == "--preserve-env" and value is None):
            return None
        if name == "--preserve-env":
            kept |= _preserved_names(value)
    return frozenset(kept)


def _preserved_names(value: str) -> set[str]:
    """`--preserve-env=LIST` の LIST (`value`。引用符を外す前の 1 語) の名前 (v0.36.11)。引用符が閉じない・空なら空集合。"""
    try:
        words = shlex.split(value)
    except ValueError:
        return set()
    if not words:
        return set()
    return set(words[0].split(","))


def _compose_sudo_env(
    outer: tuple[frozenset[str] | None, dict[str, str]],
    inner: tuple[frozenset[str] | None, dict[str, str]],
) -> tuple[frozenset[str] | None, dict[str, str]]:
    """CLI が見る env の記録 (残す起動時の env の名前, 代入の値) を、外側 → 内側の順に重ねる (v0.36.11)。

    内側に env を消す sudo があれば (`inner` の名前が None でない)、外側の代入の値もその sudo の名前の外は消える。
    """
    outer_kept, outer_values = outer
    inner_kept, inner_values = inner
    if inner_kept is None:
        return outer_kept, {**outer_values, **inner_values}
    kept = inner_kept if outer_kept is None else outer_kept & inner_kept
    survived = {k: v for k, v in outer_values.items() if k in inner_kept}
    return kept, {**survived, **inner_values}


def _sudo_env_record(
    state: tuple[frozenset[str] | None, dict[str, str]],
) -> tuple[frozenset[str], tuple[tuple[str, str], ...]] | None:
    """記録の状態を `sudo_env_candidates` の値の形にする (env を消す sudo が無ければ None。v0.36.11)。"""
    kept, values = state
    if kept is None:
        return None
    return kept, tuple(sorted(values.items()))


# セグメント先頭に現れうる shell 予約語。これらの直後がコマンド本体になる形
# (`if gh pr create; then` / `for f in *; do gh release upload ...; done` を
# `;` で割った `do gh release upload ...`) を候補として拾えるようにする。
# `for` / `case` / `select` は「コマンドではなく変数名/値」が続くので含めない。
_LEADING_RESERVED_WORDS = frozenset(
    {"if", "then", "elif", "else", "do", "while", "until", "!"}
)

# コマンド本体の**前**に置けるリダイレクト (`</dev/null gh ...` / `2>/dev/null gh ...`)。
# `>` 単独のように対象が別トークンの形もあるため group(1) の有無で消費数を変える。
_LEADING_REDIRECT_RE = re.compile(
    r"^(?:[0-9]*(?:>>|>&|>\||<>|<&|>|<)|&>>|&>)(\S*)$"
)

_CLOSER_TO_OPENER = {")": "(", "}": "{"}


def _strip_heredoc_bodies(cmd: str) -> str:
    """セグメントに取り込まれた heredoc の**本文と宣言トークン**を落とす。

    `split_on_operators` は heredoc 本文を分割しないよう同一セグメントへ取り込み、
    宣言から本文終端までは演算子でもセグメントを切らない。ここで残骸を掃除する:

    1. **本文**を落とす — 本文はコマンドの引数ではなく**データ**。残すと後段の
       option 走査 (`cli_options.find_context_options`) が本文の行をコマンドラインの
       一部として読む。実害は両方向にあり、本文の `--profile prod` で別 profile を
       検証して allow したり (false-allow)、YAML の `- --context` を指定と誤読して
       誤 deny したりする
    2. **`<<delim` の宣言トークン**も落とす — 本文を消した後まで宣言が残っていると、
       再分割のときに再び「本文待ち」と解釈され、`cat <<EOF; gh pr create` の
       `;` で切れなくなって**実行される `gh` が候補から消える**
       (R7 B の修正で演算子 flush を抑止した副作用)。宣言はもう消費済みなので
       落として構わない

    quote / 置換 / 算術の内側は構文として解釈しない — `split_on_operators` と
    **同じ `_skip_opaque`** を通す。追跡を怠ると
    `--metadata '{"k":"<<X bar"}' <<EOF` の `X` を先に登録してしまい、本文の除去に
    失敗して本文行が引数として解釈される (誤コンテキスト検証)。
    """
    if "<<" not in cmd:
        return cmd
    # 行ごとではなく全体を 1 回で読む。引用符は改行をまたぐ (`E'F` + 改行 + `\;<<$'E\'F''<<'EOF' & aws ...`
    # の 1 行目の `'` は 2 行目の `$'` までの引用符で、その後ろの `<<'EOF'` が宣言)。行ごとに読むと、
    # 前の行から続く引用符の中を構文として読み、宣言を見失ったり引用符の中を宣言と読んだりする。
    # 本文は宣言のある行の改行の直後から始まる。
    out: list[str] = []
    pending: list[tuple[str, bool]] = []
    k = 0
    n = len(cmd)
    line_start = line_end = 0  # 切り出し済みの行 (`line`) の範囲
    line = ""
    while k < n:
        opaque = _skip_opaque(cmd, k)
        if opaque is not None and opaque > k:
            out.append(cmd[k:opaque])
            k = opaque
            continue
        if cmd[k] == "<" and k + 1 < n and cmd[k + 1] == "<":
            # here-string `<<<` は heredoc ではない (本文行を持たない)。
            # `split_on_operators` と同じ guard を置かないと、3 つ目の `<` から
            # 再び `<<` を読み取って後続を delimiter と誤認する。
            if k + 2 < n and cmd[k + 2] == "<":
                out.append("<<<")
                k += 3
                continue
            # delimiter の語は行 (改行まで) の中で読む (0.29.1 までの行ごとの読みと同じ)。
            # 行は 1 度だけ切り出す。
            if not line_start <= k < line_end:
                line_start = cmd.rfind("\n", 0, k) + 1
                eol = cmd.find("\n", k)
                line_end = n if eol == -1 else eol + 1
                line = cmd[line_start:line_end]
            found = _scan_heredoc_start(line, k - line_start)
            if found is not None:
                pending.append((found[0], found[1]))
                k = line_start + found[2]  # 宣言トークンは out に入れない (= 落とす)
            else:
                out.append(cmd[k])
                k += 1
        else:
            out.append(cmd[k])
            k += 1
        if pending and cmd[k - 1] == "\n":
            # 宣言のある行の改行の直後から本文 (改行は宣言の語の `\` が飲んでいることもある)。
            for delim, strip_tabs in pending:
                found_end = _find_heredoc_end(cmd, k, delim, strip_tabs)
                if found_end is None:
                    break
                k = found_end  # 本文 + delimiter 行を出力せず読み飛ばす
            pending = []
    return "".join(out)


def _strip_leading_syntax(cmd: str) -> str:
    """コマンド本体の前に置かれた shell 構文プレフィックスを剥がす。

    対象: `(` / `{` (グルーピング)、`!` (否定)、`if`/`then`/`do` 等の予約語、
    コマンド本体前のリダイレクト。剥がさないと `(gh pr create --fill)` /
    `do gh release upload ...` / `2>/dev/null gh pr create` が行頭 anchored な
    PATTERNS (`^gh(?=\\s|$)`) に一致せず、検証をすり抜ける。
    """
    s = cmd.lstrip()
    while s:
        # 算術コマンド `(( ... ))` は**括弧を剥がしてはいけない**。剥がすと
        # `(( gh ))` が `gh` になり、bash は変数を評価するだけで CLI を実行しない
        # のに検証が走って誤 deny する (R5 P2)。判定は `split_on_operators` と
        # 同じ `_arithmetic_span` を共有する。
        if _arithmetic_span(s, 0) is not None:
            break
        # `(` はコマンド名と連結できる (`(gh pr create`)。`{` は bash では空白必須
        # だが、同じ扱いで剥がしても実害が無い。
        if s[0] in "({":
            s = s[1:].lstrip()
            continue
        m = _WORD_TOKEN_RE.match(s)
        if not m:
            break
        tok = m.group(1)
        if tok in _LEADING_RESERVED_WORDS:
            s = s[m.end():].lstrip()
            continue
        rm = _LEADING_REDIRECT_RE.match(tok)
        if rm:
            s = s[m.end():].lstrip()
            if not rm.group(1):
                # `> out.txt gh ...` のように対象が別トークンの形。
                m2 = re.match(r"^(\S+)", s)
                if m2:
                    s = s[m2.end():].lstrip()
            continue
        break
    return s


def _has_unbalanced_closer(s: str, closer: str) -> bool:
    """構文として解釈する範囲で数えて、閉じ括弧が開き括弧より多ければ True。

    quote / 置換 / 算術の内側は `_skip_opaque` で飛ばす (共有機構)。飛ばした領域は
    内部で均衡しているので、外側の均衡判定には影響しない。
    """
    opener = _CLOSER_TO_OPENER[closer]
    depth = 0
    i = 0
    n = len(s)
    while i < n:
        opaque = _skip_opaque(s, i)
        if opaque is not None and opaque > i:
            i = opaque
            continue
        if s[i] == opener:
            depth += 1
        elif s[i] == closer:
            depth -= 1
        i += 1
    return depth < 0


def _strip_trailing_syntax(cmd: str) -> str:
    """末尾の `;` / `&` と、対応する開き括弧を持たない `)` / `}` を剥がす。

    `(gh pr create --fill)` は先頭 `(` を剥がした後に `)` だけが余るため、
    ここで落とさないと self-remediation / readonly の `\\s*$` 終端 anchored
    pattern に一致しない。一方 `gh pr view $(echo 1)` の `)` は開き括弧と
    対応しているので剥がさない (引数を壊さない)。
    """
    s = cmd.rstrip()
    while s:
        last = s[-1]
        if last in ";&":
            s = s[:-1].rstrip()
            continue
        if last in _CLOSER_TO_OPENER and _has_unbalanced_closer(s, last):
            s = s[:-1].rstrip()
            continue
        break
    return s


_ASSIGNMENT_HEAD_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")


def _strip_command_path(cmd: str) -> str:
    """コマンド名のディレクトリ部と `\\` エスケープを落として basename に揃える。

    `/opt/homebrew/bin/gh pr create` / `./node_modules/.bin/firebase deploy` /
    `\\gh pr create` はいずれも実体として同じ CLI を起動するが、行頭 anchored な
    PATTERNS には一致しない。ここで正規化して照合対象に載せる
    (`\\gh` は alias を迂回する bash の記法)。

    quote を含むトークン (`"/opt/homebrew/bin/gh"`) は分解すると壊れるので触らない。
    """
    m = re.match(r"^(\S+)", cmd)
    if not m:
        return cmd
    tok = m.group(1)
    if "'" in tok or '"' in tok:
        return cmd
    # リダイレクトの語 (`2>/dev/null` / `</dev/null`) はコマンド名ではない。前置きの代入の後ろに置いた
    # リダイレクト (`AWS_PROFILE=prod 2>/dev/null aws ...`) は、同じラウンドで `_strip_leading_syntax` より
    # 先にここに来るので、basename に揃えると `null aws ...` になり、後ろの CLI が候補にならない (v0.30.3)。
    # 次のラウンドの `_strip_leading_syntax` が剥がす。
    if _LEADING_REDIRECT_RE.match(tok):
        return cmd
    # `NAME=値` の代入だけのセグメント (後ろにコマンド語が無い。後ろにあれば `_parse_leading_env` が
    # 先に剥がしている) は、コマンドの呼び出しではない。値が `/…/firebase-tools` で終わるだけで
    # basename に揃えると、firebase のコマンドとして検出され誤 deny になる。代入の値は
    # コマンド名として読まない。
    # 値に `$(` / バッククォートがある代入は、その中のコマンド置換に書かれた
    # パス付き CLI (`X=$(/usr/bin/firebase deploy)`) を従来どおり basename 化して検出する
    # (ここで返すと deny が allow に変わる)。代入だけの行は、既定の読みでは `_normalize_segment_chdir` が
    # ここを呼ばず (`_ASSIGNMENT_ONLY_RETURNED`。v0.36.8。追記 `HOME+=/x` と要素の代入 `a[1]=/x/y` も揃えない。
    # 0.36.7 までは `NAME=` の形だけを下で代入と読み、`HOME+=/x` を basename の `x` に揃えていたので、
    # `core/workdir.py` の `_env_names_changed` が HOME を変えた名前に数えなかった)、0.36.7 までの読み
    # (`_ASSIGNMENT_TAIL_READING`) でだけここに来る。後ろにコマンドがある形 (`X=$(/usr/bin/firebase deploy) aws ...`)
    # は、既定の読みでは `_parse_leading_env` が代入を飛ばすのでここに来ず、0.29.9 までの読み
    # (`_LEGACY_VALUE_READING`) でだけここに来る。
    am = _ASSIGNMENT_HEAD_RE.match(tok)
    if am and _scan_value_end(tok, am.end()) is not None:
        return cmd
    name = tok
    if name.startswith("\\") and len(name) > 1:
        name = name[1:]
    if "/" in name:
        base = name.rsplit("/", 1)[1]
        if base:
            name = base
    if name == tok:
        return cmd
    return name + cmd[m.end():]


# sudo の option のうち、後続コマンドの作業ディレクトリを変えるもの (v0.29.3)。
# [local] sudo(8): `-D directory` / `--chdir=directory` (そのディレクトリで実行)、
# `-R directory` / `--chroot=directory` (root を変えてから実行)、`-i` / `--login`
# (対象ユーザーのホームに移ってから login shell で実行)。剥がした後の候補は、コマンド中の
# `cd` を追った作業ディレクトリ (`core/workdir.py` の `segment_dirs`) とは別のディレクトリで
# 走るので、相対パスの context をどのファイルに解決するか・ディレクトリ単位の固定が効いて
# いるかを決められない (`wrapper_chdir_candidates`)。
_SUDO_CHDIR_FLAGS = frozenset({"-D", "--chdir", "-R", "--chroot", "-i", "--login"})

# `wrapper_chdir_candidates` が分解の間だけ立てる記録先 (候補の文字列の集合)。None なら記録しない。
_WRAPPER_CHDIR_SEEN: set[str] | None = None


def wrapper_chdir_candidates(command: str) -> frozenset[str]:
    """作業ディレクトリを変える wrapper (`sudo -D <dir>` 等) を剥がして得た候補の集合 (v0.29.3)。

    `extract_candidate_readings` と同じ読み (別の読みも含む) で分解し、剥がした wrapper の
    flag 領域に `_SUDO_CHDIR_FLAGS` があった候補を返す。シェル経由の wrapper の中身を分割し直した
    候補は、外側か内側のどちらかで作業ディレクトリが変わっていれば含める。同じ文字列の候補が
    wrapper 無しでも現れるときも含める (呼び出し側は「決められない」側に倒す)。
    """
    global _WRAPPER_CHDIR_SEEN
    saved = _WRAPPER_CHDIR_SEEN
    seen: set[str] = set()
    _WRAPPER_CHDIR_SEEN = seen
    try:
        extract_candidate_readings(command)
    finally:
        _WRAPPER_CHDIR_SEEN = saved
    return frozenset(seen)


# 剥がしても後続を**シェル自身**で走らせる wrapper (v0.29.3)。`time` は bash / zsh の予約語、
# `builtin` は組み込みを呼ぶ (`builtin cd sub` は両方のシェルで移動する)。`exec cd` は外部の cd で
# シェルを置き換える (後続は走らない) ので、ここに入れて外部扱いにはしない。`command` は bash では
# 組み込みの cd を呼んで移動するが、zsh では外部コマンドとして走らせ移動しない (bash 3.2 / zsh -f で
# 実測) ので、外部側に数える (どちらのシェルか分からない)。これ以外の wrapper (`nohup` / `env` /
# `sudo` / `timeout` / `xargs` / `nice` / `pnpm exec` ...) は外部プログラムで、その引数の `cd` は
# 別プロセスで走りシェルを移動させない。
_IN_SHELL_WRAPPERS = frozenset({"time", "builtin", "exec"})
# 作業ディレクトリを変えるコマンド名 (`core/workdir.py` の `_CHDIR_COMMANDS` と
# `_UNKNOWN_DIR_COMMANDS` の和)。
_DIR_COMMAND_NAMES = frozenset({"cd", "pushd", "popd", "chdir"})

# `external_chdir_candidates` が分解の間だけ立てる記録先。None なら記録しない。
_EXTERNAL_CHDIR_SEEN: set[str] | None = None
# `shell_string_candidates` が分解の間だけ立てる記録先。None なら記録しない。
_SHELL_STRING_SEEN: set[str] | None = None


def shell_string_candidates(command: str) -> frozenset[str]:
    """語を Bash のシェルが読んだとは言えない候補の集合 (v0.29.6)。

    シェル経由で実行する wrapper (`watch '...'` / `sudo -i ...` / `npx -c '...'`) から取り出した中身と、
    その中身を分割し直した段 (`watch 'true && kubectl ...'` の各段) を返す。引用符で包んだ中身は
    wrapper が起動するシェルが読み直す。引用符で包まずに並べた形 (`watch kubectl ... ~/a` /
    `sudo -i kubectl ... ~/a`) は Bash のシェルが先に展開するが、wrapper を剥がした後の文字列からは
    包んだ形かどうかを区別できないので、展開しない側に倒す (0.29.5 と同じ読み)。heredoc の本文を
    落とした宣言行を分割し直した段 (`cat <<EOF && kubectl ...`) は Bash のシェルが読む語なので含めない。
    宣言行の先頭の段がシェル経由の wrapper でも、引用符の外の区切りの後ろの段
    (`watch 'cat' <<EOF && kubectl ...` / `sudo -i cat <<EOF | kubectl ...` の kubectl) は外のシェルが
    走らせるので含めない (v0.30.4)。
    同じ文字列の候補が wrapper 無しでも現れるときも含める (呼び出し側は展開しない側に倒す)。
    読みは `extract_candidate_readings` と同じ。
    """
    global _SHELL_STRING_SEEN
    saved = _SHELL_STRING_SEEN
    seen: set[str] = set()
    _SHELL_STRING_SEEN = seen
    try:
        extract_candidate_readings(command)
    finally:
        _SHELL_STRING_SEEN = saved
    return frozenset(seen)


def external_chdir_candidates(command: str) -> frozenset[str]:
    """外部プログラムとして走る `cd` の候補の集合 (v0.29.3)。

    `nohup cd sub` / `env cd sub` / `sudo cd sub` / `timeout 5 cd sub` / `/usr/bin/cd sub`
    のように、外部プロセスで走る wrapper (`_IN_SHELL_WRAPPERS` 以外) を剥がした結果や
    パス付きのコマンド名を basename に揃えた結果が `cd` / `pushd` / `popd` / `chdir` になった
    候補を返す。分解すると `cd sub` に見えるが、シェルは移動しない。シェル経由の wrapper の中身を
    分割し直した候補は、外側が外部プログラムなら含める。読みは `extract_candidate_readings` と同じ。
    """
    global _EXTERNAL_CHDIR_SEEN
    saved = _EXTERNAL_CHDIR_SEEN
    seen: set[str] = set()
    _EXTERNAL_CHDIR_SEEN = seen
    try:
        extract_candidate_readings(command)
    finally:
        _EXTERNAL_CHDIR_SEEN = saved
    return frozenset(seen)


def _normalize_segment(cmd: str, max_iter: int = 8) -> tuple[str, dict[str, str]]:
    """wrapper と先頭 env を剥がし (正規化コマンド, 収集 env) を返す。"""
    normalized, env, *_rest = _normalize_segment_chdir(cmd, max_iter)
    return normalized, env


def _normalize_segment_chdir(
    cmd: str, max_iter: int = 8, home: str | None = None, launch_shell: bool = True
) -> tuple[str, dict[str, str], bool, bool, bool, frozenset[str], bool, bool, tuple, tuple]:
    """wrapper と先頭 env を剥がし (正規化コマンド, 収集 env, 作業ディレクトリを変えたか,
    外部プログラムを剥がしたか, シェル経由 wrapper の中身を取り出したか, 値を読めなかった代入の
    キー, heredoc の本文を落としたか, 中身を env を scrub したシェルが読むか, 正規化コマンドの
    先頭の段が見る env の記録, 正規化コマンドの全段が見る env の記録) を返す。

    9 つ目と 10 個目は、env を消す sudo (`_sudo_kept_env` が None でない) の後ろで CLI が見る env の記録
    (残す起動時の env の名前 (None は消す sudo が無い), CLI に届く代入の値) (v0.36.11。`sudo_env_candidates`)。
    代入の値は、剥がした代入の値 (自己参照で起動時の値のままの代入 (`_keeps_launch_value`) は起動時の値) のうち、
    後ろの sudo が消さないもの。値を読めなかった代入 (6 つ目に入るもの) の値は印 (`SUDO_UNREAD_VALUE`。v0.36.12)。
    10 個目は、最後にシェル経由 wrapper の中身を取り出した時点の記録 (取り出していなければ
    消す sudo の無い記録) で、中身を分割し直した 2 つ目以降の段に当てる (`watch 'sudo true && aws ...'` の aws は
    sudo の外で走る)。9 個目はそれより後の sudo と代入も含み、先頭の段に当てる。

    6 つ目は、剥がした代入のうち値を静的に読めず収集 env に入れなかったもののキー (v0.30.3。
    `_parse_leading_env` の `unread`)。内側 (後に出現) の静的な代入が同じキーにあれば外し、
    収集 env と同じく sudo の env scrub で捨てる。同じキーの素の参照だけの代入
    (`AWS_PROFILE=${AWS_PROFILE:-dev}`) は、値が hook の env の値のままなら含めない (v0.36.5。
    `_keeps_launch_value`)。7 つ目は、heredoc の本文と宣言を落としたか
    (`_strip_heredoc_bodies` で文字列が変わったか。v0.30.3)。落とした行は区切りを含んだまま返る
    (`cat <<EOF && kubectl ...`) ので、呼び出し側 (`_segment_candidates`) が分割し直す。

    8 つ目は、env を scrub する sudo (`_sudo_preserves_env(..., whole_env=True)` が偽。`-E` / `--preserve-env` の
    無い形で、`--preserve-env=LIST` も scrub に数える) を剥がした後に、シェル経由 wrapper の中身を
    取り出したか (v0.36.5)。その中身の代入の値は scrub した env のシェルが展開する
    (`sudo watch 'AWS_PROFILE=${AWS_PROFILE:-dev} aws ...'` は dev。実測) ので、自己参照の代入にも印を付ける。
    sudo の引数の代入 (`sudo AWS_PROFILE=$AWS_PROFILE aws ...`) は Bash のシェルが展開するので当てない。
    `launch_shell` が False (呼び出し側が分割し直した、そういう中身の段) なら最初から当てる。

    5 つ目は、シェル経由で実行する wrapper (`_WRAPPER_SHELL_EXEC`。`watch '...'` / `sudo -i` /
    `npx -c '...'`) の中身を取り出したか (v0.29.6)。引用符で包んだ中身は wrapper が起動するシェルが
    読み直し、包まずに並べた形と剥がした後の文字列から区別できないので、どちらも Bash のシェルが
    読んだ語とは扱わない (`shell_string_candidates`)。

    `home` (`tilde_home`) を渡すと、最初の wrapper を剥がすまでの代入 (シェル自身が行う代入) の
    値の `~` を展開する (v0.29.5)。wrapper の後ろの `NAME=値` は wrapper の引数で、bash は代入の形の
    引数の `~` を展開するが zsh は展開しない (`env K=~/a ...`。bash 3.2 / zsh -f で実測)。
    そこは 0.29.4 までと同じく展開しない。

    ただし、セグメントの先頭の構文 (`(` / `{` / `!` / `then` など) とリダイレクトの後ろに、代入・
    wrapper・パスの正規化 (`\\time` / `/usr/bin/time`) を挟まずに置いた option の無い `time` は
    bash / zsh の予約語で、後ろの代入はシェル自身が行う (`time K=~/a kubectl ...` の `~` は両方の
    シェルが HOME に展開する。v0.30.4)。剥がした後も展開を続ける。予約語として読まない位置
    (`X=1 time` / `\\time` / `nohup time` / 2 つ目の `time`) の `time` は外部の time で、代入の形の語を
    コマンド名として起動しようとして失敗し、後ろの CLI は走らない (`X=1 time` は zsh では構文エラー。
    bash 3.2 / zsh -f で実測)。そこと
    option 付きの `time -p` (zsh は `-p` をコマンド名として起動する) は従来どおり展開しない。
    bash 3.2 が予約語と読まない `! time` / `if time` / `| time` / `2>/dev/null time` は、zsh だけが
    予約語と読んで後ろの CLI を走らせる (そのとき `~` は HOME に展開される) ので、展開する側に含める。

    3 つ目は、剥がした `sudo` の flag 領域に作業ディレクトリを変える option
    (`_SUDO_CHDIR_FLAGS`) があったか。4 つ目は、シェル自身で走らせる wrapper
    (`_IN_SHELL_WRAPPERS`) 以外の wrapper を剥がしたか、パス付きのコマンド名を basename に
    揃えたか (`external_chdir_candidates`)。

    多段 (`FOO=bar sudo time mise exec -- foo`) に対応するため最大 max_iter
    回繰り返し、各段で現れた先頭 env を収集する。同名キーは内側 (後に出現 =
    コマンド本体に近い) を優先する。`AWS_PROFILE=expected env AWS_PROFILE=other
    aws ...` は `env` が内側の `other` を実行環境へ適用するため、検証も `other`
    で行う必要がある (外側優先だと実行時と異なる profile で検証が通ってしまう)。

    **sudo の env scrub 補正 (D16)**: `AWS_PROFILE=prod sudo aws ...` のように
    `sudo` の**前**に置かれたインライン env (pre-sudo env) は、`sudo` が
    `-E` / `--preserve-env` / `--preserve-env=LIST` 無しに継承環境を scrub する
    ため、実行時の `sudo aws ...` には伝播しない。これを検証 subprocess に渡すと
    「検証は prod / 実行は別アカウント」の非対称が生じ、未承認 profile で mutating
    コマンドが通る false-allow になる。そのため preserve-env 指定の無い `sudo` を
    跨いだ時点で、それまでに収集した pre-sudo env を破棄する。env を捨てると検証は
    デフォルト環境で走り deny されうるが、それは安全方向 (false-allow → 安全側
    deny)。`sudo` 直後の command-line env (`sudo FOO=bar cmd` の post-sudo env) は
    sudo 自身が target へ渡すため破棄せず伝播を維持する。env scrub は `sudo` 固有
    の挙動で、`time` / `nohup` / `command` / `exec` / `env` 等の他 wrapper は
    pre-wrapper env を素通しするため従来どおり伝播する。
    """
    collected: dict[str, str] = {}
    unread: set[str] = set()
    chdir = False
    external = False
    reread = False
    # env を scrub する sudo を剥がしたか / その後でシェル経由 wrapper の中身を取り出したか (docstring の 8 つ目)
    scrubbed = False
    scrubbed_shell = not launch_shell
    # env を消す sudo の後ろで CLI が見る env の記録 (docstring の 9 つ目) と、最後にシェル経由 wrapper の中身を取り出した
    # 時点の記録 (10 個目)
    sudo_env: tuple[frozenset[str] | None, dict[str, str]] = (None, {})
    sudo_env_all = sudo_env
    # heredoc 本文はデータであってコマンドラインではない。先に落としておかないと
    # 後段の option 走査が本文の行を引数として読む (`_strip_heredoc_bodies` 参照)。
    raw = cmd
    cmd = _strip_heredoc_bodies(cmd)
    heredoc = cmd != raw
    # 次の語を `time` の予約語として読める位置か (代入・wrapper・パスの正規化をまだ挟んでいない。docstring)
    reserved_position = True
    # 最後に剥がした wrapper が option の無い `env` か (v0.36.10)。後ろのラウンドの頭の語は、コマンドの語に届くまで env の
    # 引数 (間のリダイレクト (`env FOO=1 2>/dev/null $(cat .env) aws ...`) は次のラウンドの `_strip_leading_syntax` が
    # 剥がす)。コマンドの語に届いた後のラウンドで頭の語を読み直しても、`$` も backtick も無い語なら何もしない。
    # 頭のコマンドの語に `$` か backtick があれば (`env FOO=1 $CMD aws ...`)、どのコマンドが走るか決められない語として
    # 飛ばす (後ろが CLI の呼び出しでなければ `_segment_candidates` が読み直す)
    env_operands = False
    for _ in range(max_iter):
        before = cmd
        # 構文プレフィックス → 先頭 env → コマンド名のパス正規化 の順。
        # env 割当の前にリダイレクトや `(` が来る形 (`(FOO=bar gh ...`) と、
        # env の後ろにパス付きコマンドが来る形 (`FOO=bar /usr/bin/gh ...`) の
        # 両方を 1 ラウンドで畳めるようにしてある。
        cmd = _strip_leading_syntax(cmd)
        round_unread: set[str] = set()
        assigned = cmd
        launch_env = None if scrubbed_shell else _SELF_REFERENCE_ENV
        launch_kept: dict[str, str] = {}
        cmd, env = _parse_leading_env(cmd, home, round_unread, launch_env, launch_kept)
        # sudo の env の記録に印を付ける名前 (下)。名前を読める語だけを飛ばしたなら `UNKNOWN_ENV` の代わりにその名前 (v0.36.13)
        record_unread = round_unread
        if env_operands:
            # env の引数の名前=値と読めない語 (`env $(cat .env | xargs) aws ...`) を飛ばす (飛ばした候補には `UNKNOWN_ENV` の印が
            # 付き、固定とみなされない)。飛ばした後ろの自己参照の代入の値も sudo の env の記録に入れる (v0.36.13。名前を読めない
            # 語があれば記録に `UNKNOWN_ENV` の印が付き、`core/dispatcher.py` の `_sudo_verify_envs` は照合を足さない)
            cmd, env, named = _skip_unreadable_env_operands(cmd, env, home, round_unread, launch_env, launch_kept)
            if named is not None:
                record_unread = (round_unread - {UNKNOWN_ENV}) | named
        if cmd != assigned:
            reserved_position = False  # `X=1 time ...` の time は外部の time
        collected.update(env)  # 内側 (後段) が外側を上書きする
        unread.difference_update(env)
        unread.update(round_unread)
        # 値を読めなかった代入は、値の代わりに印を記録する (v0.36.12。`SUDO_UNREAD_VALUE`。後ろの sudo が消せば印も消える)。
        # 同じ段の前の静的な値が収集 env に残る代入 (`AWS_PROFILE=dev AWS_PROFILE=$(z)`) は、照合の env と同じく静的な値
        sudo_env = (
            sudo_env[0],
            {**sudo_env[1], **dict.fromkeys(record_unread, SUDO_UNREAD_VALUE), **launch_kept, **env},
        )
        pathed = cmd
        # 代入だけの行 (コマンドの呼び出しではない) は basename に揃えない (`_ASSIGNMENT_ONLY_RETURNED`。v0.36.8)
        if not _ASSIGNMENT_ONLY_RETURNED:
            cmd = _strip_command_path(cmd)
        if cmd != pathed:
            reserved_position = False  # `\time` / `/usr/bin/time` は予約語ではない
            if "/" in pathed.split(None, 1)[0]:
                external = True  # `/usr/bin/cd sub` は外部の cd (`\cd` は組み込みのまま)
            if _inner_path_command(pathed.split(None, 1)[0]):
                # 置換の中のパス付きコマンド (0.29.9 / 0.36.7 / 0.36.9 の読みの候補。`sudo X=$(/usr/bin/firebase deploy)
                # aws ...` の firebase) は、この行を読むシェルが sudo の前に走らせる (docstring の 9 つ目。v0.36.11)
                sudo_env = sudo_env_all
        # sudo を剥がす直前の判定: preserve-env 指定が無ければ、ここまでに集めた
        # pre-sudo env を sudo が scrub するので破棄する。剥がし自体は
        # _strip_one_wrapper に委ねる (sudo の flag 消費規則と一致させる)。
        toks = _tokens(cmd)
        sudo_kept = None
        if toks and toks[0] == "sudo":
            rest_after_sudo = _drop_tokens(cmd, 1)
            if not _sudo_preserves_env(rest_after_sudo):
                collected.clear()
                unread.clear()
            # `--preserve-env=LIST` も LIST の外を scrub する (sudo(8))。収集 env は保持に倒す (誤 deny を増やすだけの
            # 側) が、自己参照の代入の読みでは scrub に倒す (保持と読むと印が外れる側。docstring の 8 つ目)
            if not _sudo_preserves_env(rest_after_sudo, whole_env=True):
                scrubbed = True
            if _has_flag(rest_after_sudo, "sudo", _SUDO_CHDIR_FLAGS):
                chdir = True
            sudo_kept = _sudo_kept_env(rest_after_sudo)
        stripped, via_shell = _strip_one_wrapper_kind(cmd)
        if stripped is not None:
            if sudo_kept is not None:
                # env を消す sudo (docstring の 9 つ目)。剥がした sudo だけを数える
                sudo_env = _compose_sudo_env(sudo_env, (sudo_kept, {}))
            if via_shell:
                reread = True
                if scrubbed:
                    scrubbed_shell = True
                sudo_env_all = sudo_env
            # option 付きの `time -p` / `time --` / `builtin --` は、zsh では後ろの cd を走らせない
            # (bash も `time --` は走らせない)。シェル内の wrapper とみなさず外部側に倒す
            optioned = len(toks) > 1 and toks[1].startswith("-")
            if not toks or toks[0] not in _IN_SHELL_WRAPPERS or optioned:
                external = True
            cmd = stripped
            # wrapper の後ろの代入の形の引数は展開しない。予約語の `time` の後ろの代入は展開する (docstring)
            if not (reserved_position and toks[:1] == ["time"] and not optioned):
                home = None
            reserved_position = False
            # 剥がした `env` は option の無い形だけ (`_strip_one_wrapper_kind`)。後ろの語は env の引数
            env_operands = toks[:1] == ["env"]
            continue
        # wrapper は剥がれなかったが構文 / env / パスの正規化が進んだなら、
        # その結果に対してもう一度 wrapper 判定をやり直す。
        if cmd == before:
            break
    return (
        _strip_trailing_syntax(cmd), collected, chdir, external, reread, frozenset(unread), heredoc,
        scrubbed_shell, sudo_env, sudo_env_all,
    )


def strip_transparent_wrappers(cmd: str, max_iter: int = 6) -> str:
    """後続コマンドの挙動を変えない wrapper と先頭の env 割当を剥がす。

    多段 (sudo time mise exec -- foo) に対応するため最大 max_iter 回繰り返す。
    収集した env は捨てる (env も必要なら _normalize_segment を使う)。
    """
    return _normalize_segment(cmd, max_iter)[0]


def extract_candidates(command: str) -> list[tuple[str, dict[str, str]]]:
    """検証対象候補の断片と、その断片のインライン env の dict を返す。

    - `cd /tmp && FOO=bar gh pr create`
        → [(`cd /tmp`, {}), (`gh pr create`, {"FOO": "bar"})]
    - `AWS_PROFILE=prod aws s3 ls`
        → [(`aws s3 ls`, {"AWS_PROFILE": "prod"})]
    - `sudo time mise exec -- firebase deploy` → [(`firebase deploy`, {})]
    - `gh auth status && gh pr list`
        → [(`gh auth status`, {}), (`gh pr list`, {})]
    - `true & kubectl apply -f x.yaml` → [(`true`, {}), (`kubectl apply -f x.yaml`, {})]

    env は検証 subprocess に渡され、コマンド実行時と同条件でアカウント検証する
    (インライン `AWS_PROFILE` 等を剥がすだけで検証に使わない非対称を解消)。
    区切りの演算子も要るときは `extract_candidates_with_separators`。

    bash と zsh で分解が割れる形 (`extract_candidate_readings`) は、どの読みの候補も返す
    (既定の読みの候補の後ろに、別の読みにだけある候補を足す)。
    """
    return merge_readings(extract_candidate_readings(command))


def merge_readings(
    readings: list[list[tuple[str, dict[str, str], str]]],
) -> list[tuple[str, dict[str, str]]]:
    """`extract_candidate_readings` の結果を `extract_candidates` の形に畳む (既定の読みの候補の後ろに、
    別の読みにだけある候補を足す)。並びは読みをまたいだ出現順ではない (順序が要る判定は読みごとに辿る)。"""
    first, *others = readings
    out = [(cand, env) for cand, env, _sep in first]
    seen = {(cand, tuple(sorted(env.items()))) for cand, env in out}
    for reading in others:
        for cand, env, _sep in reading:
            key = (cand, tuple(sorted(env.items())))
            if key not in seen:
                seen.add(key)
                out.append((cand, env))
    return out


def extract_candidate_readings(
    command: str, legacy_values: bool = True,
) -> list[list[tuple[str, dict[str, str], str]]]:
    """コマンドの読み方ごとの `extract_candidates_with_separators` の結果 (先頭が既定の読み)。

    次の形があるときだけ、別の読みを足す (同じ結果になる読みは足さない):

    - zsh の読み: パラメータ展開の中に素の `{` があるとき。`${...}` の中の素の `{` を数える
      (`echo ${x:-{} #}; aws ...` の aws は zsh でだけ走る)
    - bash の読み: `=(` があるとき (配列代入 `name=(`)。閉じの直後の `#` を語の続きと読み
      (`a=(1 2)# ; aws ...` の aws は bash でだけ走る)、中の `(` で行の残りを読み捨てる
    - ANSI-C の読み: `$'` があるとき。`$'...'` の中の `\'` で引用符を閉じない
      (`echo $'\'' ; aws ...` の aws は bash / zsh とも走る)。bash / zsh の読みも ANSI-C で読む

    - 0.29.9 までの代入の値の読み (`_LEGACY_VALUE_READING`): 上の読み (既定の読みを含む) の分解で、
      0.29.9 の読みがコマンドの候補を作っていた形の先頭の代入 (置換の中のパス付きコマンド・空白を含む
      `${...}`) を読んだとき、その読みを 0.29.9 までの代入の値の読みでもう一度分解する
      (`X=$(/usr/bin/firebase deploy) aws ...` の firebase を、0.29.9 と同じく候補に残す)。
      シェルの読み方ではなく、0.29.9 の候補を落とさないための読みなので、`legacy_values=False` で
      足さずに返せる (`core/workdir.py` の `sure_chdirs` は読みの数を数えるときに足さない。足すと
      `cd sub && X=$(/bin/date +%s) firebase deploy` の `cd sub` を確実とみなさなくなる)
    - 0.36.7 までの代入だけの行の読み (`_ASSIGNMENT_TAIL_READING`。v0.36.8): 上の読み (既定の読みを含む) の分解で、
      0.36.7 の候補 (最初に値を飛ばした代入から後ろ) が置換の中のパス付き CLI を basename で拾っていた代入だけの行
      (`X=1 Y=$(/usr/bin/firebase deploy)`) を読んだとき、その読みを 0.36.7 までの読みでもう一度分解する。
      0.29.9 の読みと同じく、シェルの読み方ではないので `legacy_values=False` では足さない
    - 区切りで値を終える読み (`_GLUED_SEPARATOR_READING`。v0.36.12): 上の読み (既定の読みと zsh / bash / ANSI-C の読み) の
      分解で、代入の値の直後に空白なしで区切りと次の語を続けた形 (`watch 'X=1;aws s3 rm ...'` の中身) を読んだとき、
      その読みを、区切りで値を終える読みでもう一度分解する (`X=1` の段と aws の段)。bash も zsh も区切りで語を終える
      ので、シェルの読み方の違いではない (0.36.11 までの候補を落とさないために、既定の読みを残して和を取る)。
      `legacy_values=False` では足さない (`sure_chdirs` の読みの数を変えない)
    - 0.36.9 の読み (env の引数を飛ばさない読み。v0.36.10): 上の読みのどれかが option の無い `env` の引数の
      名前=値と読めない語を飛ばしたとき (`_ENV_OPERANDS_USED`。`_skip_unreadable_env_operands`)、飛ばさずに上の読みを
      全部取り直して足す。取り直した読みは 0.36.9 の `extract_candidate_readings` の結果と同じなので、0.36.9 の読みの
      候補と、その区切り・env はどれも残る (飛ばす読みは候補と印を足す側にだけ働く)。`legacy_values=False` では
      取り直した読みだけを返す (語を飛ばすかはシェルの読み方の違いではないので、読みの数を 0.36.9 と同じにする。
      `sure_chdirs` が読みの数で `cd` を確実とみなすかを決める)

    どれも既定の読みに足す側で、既定の読みの候補は減らない。読みごとに区切りの並びを保つので、
    `cd` の追跡 (`core/workdir.py`) は読みごとに辿る。
    """
    global _ENV_OPERANDS_USED, _ENV_OPERAND_SKIP
    saved = _ENV_OPERANDS_USED, _ENV_OPERAND_SKIP
    _ENV_OPERANDS_USED = False
    try:
        readings = _candidate_readings(command, legacy_values)
        if _ENV_OPERANDS_USED:
            _ENV_OPERAND_SKIP = False
            if not legacy_values:
                return _candidate_readings(command, legacy_values)
            for other in _candidate_readings(command, legacy_values):
                if other not in readings:
                    readings.append(other)
    finally:
        _ENV_OPERANDS_USED, _ENV_OPERAND_SKIP = saved
    return readings


def _candidate_readings(
    command: str, legacy_values: bool,
) -> list[list[tuple[str, dict[str, str], str]]]:
    """`extract_candidate_readings` の、0.36.9 の読みを足す前の読みの列 (今の `_ENV_OPERAND_SKIP` で分解する)。"""
    global _LEGACY_VALUE_SEEN, _ASSIGNMENT_TAIL_SEEN, _GLUED_SEPARATOR_SEEN
    saved_seen = (_LEGACY_VALUE_SEEN, _ASSIGNMENT_TAIL_SEEN, _GLUED_SEPARATOR_SEEN)
    _LEGACY_VALUE_SEEN = _ASSIGNMENT_TAIL_SEEN = _GLUED_SEPARATOR_SEEN = False
    try:
        readings = [extract_candidates_with_separators(command)]
        legacy = [None] if _LEGACY_VALUE_SEEN else []
        tails = [None] if _ASSIGNMENT_TAIL_SEEN else []
        glued = [None] if _GLUED_SEPARATOR_SEEN else []
        alternatives = _alternative_readings(command)
        for zsh, bash in alternatives:
            _LEGACY_VALUE_SEEN = _ASSIGNMENT_TAIL_SEEN = _GLUED_SEPARATOR_SEEN = False
            with _reading(zsh, bash):
                other = extract_candidates_with_separators(command)
            if _LEGACY_VALUE_SEEN:
                legacy.append((zsh, bash))
            if _ASSIGNMENT_TAIL_SEEN:
                tails.append((zsh, bash))
            if _GLUED_SEPARATOR_SEEN:
                glued.append((zsh, bash))
            if other not in readings:
                readings.append(other)
        for config in legacy if legacy_values else ():
            with _legacy_value_reading(config):
                other = extract_candidates_with_separators(command)
            if other not in readings:
                readings.append(other)
        for config in tails if legacy_values else ():
            with _assignment_tail_reading(config):
                other = extract_candidates_with_separators(command)
            if other not in readings:
                readings.append(other)
        for config in glued if legacy_values else ():
            with _glued_separator_reading(config):
                other = extract_candidates_with_separators(command)
            if other not in readings:
                readings.append(other)
    finally:
        _LEGACY_VALUE_SEEN, _ASSIGNMENT_TAIL_SEEN, _GLUED_SEPARATOR_SEEN = saved_seen
    return readings


def _alternative_readings(command: str) -> list[tuple[bool, bool]]:
    """`extract_candidate_readings` が足す別の読み ((zsh の読みか, bash の読みか) の列)。"""
    alternatives = []
    # 起動条件は、分割器と同じく行の継続 (`\` + 改行) を取り除いた文字列で見る (`a=\` + 改行 + `(` も
    # 配列代入)。多めに起動しても候補が増えるだけで、既定の読みは変わらない。
    probe = command.replace("\\\n", "")
    if "$'" in probe:
        alternatives.append((False, False))
    # bash の読みの起動は、zsh / ANSI-C と同じく文字列の中身で決める (配列代入の `(` は必ず `=(` と
    # 並ぶ)。既定の読みが配列代入を読んだかで決めると、既定の読みが `$'\''` の 3 つ目の `'` から
    # 後ろを引用符の中と読む `echo $'\'' ; a=(1 2)# ; aws ...` で起動せず、aws を落とす (bash 3.2 で走る)。
    if "=(" in probe:
        alternatives.append((False, True))
    if "${" in probe and probe.count("{") > probe.count("${"):
        alternatives.append((True, False))
    return alternatives


@contextlib.contextmanager
def _legacy_value_reading(config: tuple[bool, bool] | None):
    """0.29.9 までの代入の値の読み (`_LEGACY_VALUE_READING`) に切り替える (v0.29.10)。

    `config` は重ねる別の読み (`_reading` の (zsh, bash))。None なら既定の読みのまま。
    """
    global _LEGACY_VALUE_READING
    saved = _LEGACY_VALUE_READING
    _LEGACY_VALUE_READING = True
    try:
        if config is None:
            yield
        else:
            with _reading(*config):
                yield
    finally:
        _LEGACY_VALUE_READING = saved


@contextlib.contextmanager
def _assignment_tail_reading(config: tuple[bool, bool] | None):
    """0.36.7 までの代入だけの行の読み (`_ASSIGNMENT_TAIL_READING`) に切り替える (v0.36.8)。

    `config` は重ねる別の読み (`_reading` の (zsh, bash))。None なら既定の読みのまま。
    """
    global _ASSIGNMENT_TAIL_READING
    saved = _ASSIGNMENT_TAIL_READING
    _ASSIGNMENT_TAIL_READING = True
    try:
        if config is None:
            yield
        else:
            with _reading(*config):
                yield
    finally:
        _ASSIGNMENT_TAIL_READING = saved


@contextlib.contextmanager
def _glued_separator_reading(config: tuple[bool, bool] | None):
    """区切りで値を終える読み (`_GLUED_SEPARATOR_READING`) に切り替える (v0.36.12)。

    `config` は重ねる別の読み (`_reading` の (zsh, bash))。None なら既定の読みのまま。
    """
    global _GLUED_SEPARATOR_READING
    saved = _GLUED_SEPARATOR_READING
    _GLUED_SEPARATOR_READING = True
    try:
        if config is None:
            yield
        else:
            with _reading(*config):
                yield
    finally:
        _GLUED_SEPARATOR_READING = saved


@contextlib.contextmanager
def _reading(zsh: bool, bash: bool):
    """分解の読み方を一時的に切り替える (別の読みは ANSI-C で読む。`$(` / `${` の終端の memo も捨てる)。"""
    global _ZSH_READING, _BASH_READING, _ANSI_C_READING
    saved = (_ZSH_READING, _BASH_READING, _ANSI_C_READING)
    _ZSH_READING, _BASH_READING, _ANSI_C_READING = zsh, bash, True
    _DOLLAR_MEMO.text = None
    try:
        yield
    finally:
        _ZSH_READING, _BASH_READING, _ANSI_C_READING = saved
        _DOLLAR_MEMO.text = None


def extract_candidates_with_separators(
    command: str,
) -> list[tuple[str, dict[str, str], str]]:
    """`extract_candidates` の各候補に、そのセグメントの直後の区切りを添えて返す。

    区切りは `split_with_separators` と同じ (`&` = バックグラウンド、`""` = 末尾)。
    正規化した結果をもう一度分割した候補 (シェル経由 wrapper の中身・heredoc の本文を
    落とした後の宣言行) は、中の区切りをそのまま使い、最後の 1 つにだけ外側の区切りを付ける。
    正規化して空になったセグメントは候補にならず、その区切りも捨てる。
    返すのは現在の読み (既定の読み) の結果だけ。別の読みも要るときは `extract_candidate_readings`。
    """
    global _GH_UNREAD_SEEN
    out: list[tuple[str, dict[str, str], str]] = []
    # 行頭の代入の値の `~` はシェルが HOME に展開する (v0.29.5。`tilde_home`)。分割し直した中身
    # (`_segment_candidates` の parts) は、heredoc の本文を落とした行の段なら展開し、シェル経由
    # wrapper の中身なら 0.29.4 までと同じく展開しない (v0.30.2)。
    home = tilde_home(command)
    for seg, sep in split_with_separators(command):
        _GH_UNREAD_SEEN = False
        found = _segment_candidates(seg, sep, home)
        # gh の token / host の env に読めない値を代入したセグメント
        # (`GH_TOKEN=$(gh auth token --user x) gh pr create`) の gh は、0.29.9 と同じく読む
        # (`_GH_IDENTITY_ENV`)。セグメントごと 0.29.9 の読みで分解し直す (0.29.9 の読みの中で印が立っても、
        # 分解し直した結果は同じ)。
        # gh の無いセグメント (`GH_TOKEN=$(z) aws ...`) は、ほかの代入と同じく値を飛ばして後ろを照合する。
        if _GH_UNREAD_SEEN and any(cand.split(None, 1)[:1] == ["gh"] for cand, *_rest in found):
            with _legacy_value_reading(None):
                found = _segment_candidates(seg, sep, home)
        for cand, env, cand_sep, chdir, external, reread, unread, sudo_env in found:
            _note_chdir(cand, chdir, external, reread=reread, unread=unread, sudo_env=sudo_env)
            out.append((cand, env, cand_sep))
    return out


def _segment_candidates(
    seg: str, sep: str, home: str | None
) -> list[tuple[str, dict[str, str], str, bool, bool, bool, frozenset[str], tuple | None]]:
    """1 つのセグメントの候補 (候補, env, 区切り, chdir, external, reread, 値を読めなかった代入のキー,
    env を消す sudo の後ろで CLI が見る env の記録) の列 (`extract_candidates_with_separators` の 1 セグメント分。
    最後の 5 つは `_note_chdir` に渡す)。

    env の引数の名前=値と読めない語を飛ばした (`_skip_unreadable_env_operands`) 読みで、その env が起動する段の
    候補が gh 以外の CLI の呼び出しでなければ (`_note_skipped_env_operands`。`env $(cat .env) cd sub` /
    `env $(x) node a.js` / `env $(cat .env)` / `env $(cat .env) gh pr create` / シェル経由 wrapper の中の `cd ..`)、
    セグメントを飛ばさずに読み直す (v0.36.10。0.36.8 と同じ候補。env が起動する外部プログラムの `cd` や `export` を、
    作業ディレクトリや環境変数を変える段と読む候補を増やさない)。見るのは飛ばした env が起動する段だけで、heredoc の
    行の別の段 (`cat <<EOF && env $(x) aws ...` の `cat`) は見ない。
    """
    global _ENV_OPERAND_SKIP, _GH_UNREAD_SEEN, _LEGACY_VALUE_SEEN, _ASSIGNMENT_TAIL_SEEN
    # 読み直す前に戻す印 (飛ばした読みが、飛ばした語の後ろの代入を読んで立てた印。gh の候補を 0.29.9 の読みに回す印と、
    # 0.29.9 / 0.36.7 の読みを足す印。戻さないと、0.36.8 が足さなかった読みを足す)
    flags = (_GH_UNREAD_SEEN, _LEGACY_VALUE_SEEN, _ASSIGNMENT_TAIL_SEEN)
    found, unsure = _segment_candidates_once(seg, sep, home)
    if unsure:
        _GH_UNREAD_SEEN, _LEGACY_VALUE_SEEN, _ASSIGNMENT_TAIL_SEEN = flags
        skip = _ENV_OPERAND_SKIP
        _ENV_OPERAND_SKIP = False
        try:
            found, _unsure = _segment_candidates_once(seg, sep, home)
        finally:
            _ENV_OPERAND_SKIP = skip
    return found


# env の引数の名前=値と読めない語を飛ばした読みを使う CLI の名前 (v0.36.10)。gh は含めない: 展開の結果は gh の
# token / host の env (`_GH_IDENTITY_ENV`) も代入しうるので、値を読めない token の代入 (`GH_TOKEN=$(cmd) gh ...`) と
# 同じく照合しない (自動切替もしない。0.36.8 と同じ候補)。0.29.9 の読みで分解し直す経路 (`_GH_UNREAD_SEEN`) は
# セグメントの全段を読み直し、同じセグメントの別の段の値を読めない代入 (`X=$(date) aws ...`) で剥がすのをやめる
# ので使わない。
_ENV_SKIP_CLI_NAMES = _BIN_RUNNER_NAMES - {"gh"}


def _bin_name(candidate: str) -> str:
    """候補 `candidate` の頭の語を `_BIN_RUNNER_NAMES` の名前の形に揃えたもの (頭の語が無ければ空文字。v0.36.10)。

    `@<版>` を外し、`firebase-tools` は `firebase` と読む (`services/firebase.py` の `_CLI` は `firebase-tools@13` /
    `firebase@13` も firebase に、`core/unverified.py` の `_CLI_RE` は `wrangler@3` も wrangler に照合する。
    `npx firebase-tools deploy` の候補は `firebase-tools deploy`)。`aws@1` のような、どの service も照合しない名前も
    CLI の名前と読む (多めに数える側。飛ばした読みの候補もどの service にも一致しない)。
    """
    head = candidate.split(None, 1)[:1]
    if not head:
        return ""
    name = head[0].split("@", 1)[0]
    return "firebase" if name == "firebase-tools" else name


def _note_skipped_env_operands(candidate: str) -> bool:
    """env の引数の名前=値と読めない語を飛ばした段の候補 `candidate` が、飛ばした読みを使う CLI の名前
    (`_ENV_SKIP_CLI_NAMES`。`_bin_name`) で始まらない (空の候補を含む) か (v0.36.10。`_segment_candidates` が飛ばさずに
    読み直す)。"""
    return _bin_name(candidate) not in _ENV_SKIP_CLI_NAMES


def _segment_candidates_once(
    seg: str, sep: str, home: str | None
) -> tuple[list[tuple[str, dict[str, str], str, bool, bool, bool, frozenset[str], tuple | None]], bool]:
    """`_segment_candidates` の 1 回分の読み。(候補の列, env の引数を飛ばした段に CLI の呼び出しでない候補が
    あるか (空になった段を含む)) を返す。

    分割し直した段の、env を消す sudo の記録 (v0.36.11) は、段を取り出した経路で決まる: 先頭の段は
    `_normalize_segment_chdir` の 9 つ目 (`sudo cat <<EOF && aws ...` の cat / `watch 'sudo true && aws ...'` の true)、
    2 つ目以降の先頭の段 (シェル経由 wrapper の中身の段) は 10 個目 (`sudo watch 'true && aws ...'` の aws は sudo の
    後ろ、`watch 'sudo true && aws ...'` の aws は外)、heredoc の本文を落とした行の引用符の外の区切りの後ろの段
    (`sudo cat <<EOF && aws ...` の aws) は外のシェルで走るので記録しない。その上に段自身の sudo と代入を重ねる
    (`_compose_sudo_env`)。
    """
    global _ENV_OPERANDS_SKIPPED
    _ENV_OPERANDS_SKIPPED = False
    (
        normalized, env, chdir, external, reread, unread, heredoc, scrubbed_shell, sudo_env, sudo_env_all
    ) = _normalize_segment_chdir(seg, home=home)
    skipped = _ENV_OPERANDS_SKIPPED
    if not normalized:
        return [], skipped
    # シェル経由 wrapper のクォートを剥がすと、中身が複合コマンドのことがある
    # (`watch 'gh pr create && aws s3 rm x'`)。剥がした結果をもう一度分割して
    # 各段を候補にする。分割が要らない通常のセグメントはここを素通りする。
    # 前置きの代入を剥がした結果が区切りで始まるとき (分割が閉じない配列代入の中と読んだ
    # `a=(<<E \` + 改行 + `a+=(x)y ; aws ...` の代入を剥がすと `; aws ...` が残る) も分割し直す。
    # 区切りの付いたままの形を候補にすると、後ろの CLI に一致しない。
    parts = split_with_separators(normalized)
    if len(parts) > 1 or (parts and normalized[0] in ";&|"):
        found = []
        last = len(parts) - 1
        # 段の行頭の代入の値の `~` も、Bash のシェルが行う代入なら展開する (v0.30.2。
        # `cat <<EOF && KUBECONFIG=~/a kubectl ...`)。シェル経由 wrapper の中身 (外側の `reread`) の
        # 代入は、wrapper が起動するシェルが読み直すので展開しない (option の値の `~` と同じ条件)。
        # 段の中の wrapper の後ろの代入は `_normalize_segment_chdir` が展開しない。
        # 先頭の段がシェル経由 wrapper でも、heredoc の本文を落とした行の引用符の外の区切りの後ろの段
        # (下の `outer`。`watch 'cat' <<EOF && KUBECONFIG=~/a kubectl ...`) は外のシェルが走らせるので、
        # 外側の `reread` を継がない (v0.30.4。0.30.3 までは全段を wrapper の中身として読んでいた)。
        part_home = None if reread else home
        # 外側の前置きの代入 (env と、値を読めなかった代入のキー) が効く段も、段を取り出した経路で
        # 決まる (v0.30.3)。heredoc の本文を落とした行の前置きの代入は、行の先頭のコマンドにだけ効く
        # (`AWS_PROFILE=prod cat <<EOF | aws ...` の aws は起動時の AWS_PROFILE で走る。bash 3.2 /
        # zsh -f で実測)。0.30.2 までは後ろの段にも継いでいた。シェル経由 wrapper の中身
        # (`AWS_PROFILE=prod watch 'true && aws ...'`) は wrapper が起動するシェルに渡るので全段に効く。
        # 区切りが wrapper の引用符の外にある行 (`AWS_PROFILE=prod watch 'true' <<EOF && aws ...`) の
        # 後ろの段は外のシェルで走るので、wrapper の有無によらず先頭の段 (シェル経由 wrapper の中身の段を
        # 含む) だけ (heredoc の本文を落とした行に引用符の外の区切りがあるかで分ける)。`parts` は wrapper の
        # 中身の段と外の段を平らに並べるので、外の段の数を引いた頭の `head_parts` 個が先頭の段にあたる
        # (`AWS_PROFILE=prod npx -c 'true && aws ...' <<EOF ; aws ...` の中の aws は前置きの値で走る)。
        # 前置きの代入を剥がした残りが `;` / `&&` / `||` で始まるとき (代入の後ろにコマンド語が無い) は、
        # その代入が export 済みの変数なら後ろのコマンドに効くので、0.30.2 までと同じく全段に継ぐ。
        # `|` / `&` で始まるときは、後ろの段がサブシェルで走るのでどの段にも継がない。
        outer_stages = len(split_with_separators(_strip_heredoc_bodies(seg))) if heredoc else 1
        line_stages = outer_stages > 1
        head_parts = max(1, len(parts) - (outer_stages - 1))
        no_word_here = normalized.startswith((";", "&&", "||"))
        no_word_sub = not no_word_here and normalized[:1] in "|&"
        first_only = line_stages and not no_word_here
        unsure = False
        for k, (part, inner_sep) in enumerate(parts):
            # heredoc の本文を落とした行の、引用符の外の区切りの後ろの段 (先頭の段の外。heredoc の無い行と、
            # 外の区切りの無い行は head_parts が段の数になるので当たらない)
            outer = k >= head_parts
            # 外側の前置きの代入 (と、外側で飛ばした env の引数) が効く段か (下のコメント)
            inherits = not first_only or (k < head_parts and not no_word_sub)
            # env を scrub した sudo の後ろのシェル経由 wrapper の中身の段は、そのシェルが代入を展開する
            # (v0.36.5。`_normalize_segment_chdir` の 8 つ目)。外の段は Bash のシェルが展開する
            _ENV_OPERANDS_SKIPPED = False
            (
                inner, inner_env, inner_chdir, inner_external, inner_reread, inner_unread, _heredoc,
                _scrubbed, inner_sudo_env, _inner_sudo_env_all,
            ) = _normalize_segment_chdir(
                part, home=home if outer else part_home, launch_shell=outer or not scrubbed_shell
            )
            # 段が見る env の記録 (docstring)
            base_sudo_env = (None, {}) if outer else (sudo_env if k == 0 else sudo_env_all)
            # 外側で飛ばした env が起動する段 (外側の代入を継ぐ段) と、段の中で飛ばした段 (v0.36.10。docstring)
            if (skipped and inherits) or _ENV_OPERANDS_SKIPPED:
                unsure |= _note_skipped_env_operands(inner)
            if inner:
                # 分割し直した段の語を Bash のシェルが読むかは、段を取り出した経路で決まる。シェル経由
                # wrapper の中身 (外側の `reread`) と、段自身がシェル経由 wrapper の形 (`inner_reread`) は
                # Bash のシェルの語と扱わない (`shell_string_candidates`)。heredoc の本文を落とした
                # 宣言行と、前置きの代入を剥がした残りは、Bash のシェルが読む語 (`cat <<EOF && kubectl --kubeconfig ~/a ...` の `~` は展開される)。
                # 先頭の段がシェル経由 wrapper の行でも、`outer` の段は Bash のシェルが読む語
                outer_env = env if inherits else {}
                outer_unread = unread if inherits else frozenset()
                found.append((
                    inner,
                    {**outer_env, **inner_env},
                    sep if k == last else inner_sep,
                    chdir or inner_chdir,
                    external or inner_external,
                    (reread and not outer) or inner_reread,
                    frozenset(outer_unread.difference(inner_env)) | inner_unread,
                    _sudo_env_record(_compose_sudo_env(base_sudo_env, inner_sudo_env)),
                ))
        return found, unsure
    return (
        [(normalized, env, sep, chdir, external, reread, unread, _sudo_env_record(sudo_env))],
        skipped and _note_skipped_env_operands(normalized),
    )


# `unread_env_candidates` が分解の間だけ立てる記録先 (候補の文字列 → キーの集合)。None なら記録しない。
_UNREAD_ENV_SEEN: dict[str, set[str]] | None = None
# 同じく分解の間だけ立てる、自己参照の代入の値を hook の env の値のままと読むキーと値 (`_self_reference_env`)。
# None なら自己参照の代入にも印を付ける (`_parse_leading_env` の `launch_env`)。
_SELF_REFERENCE_ENV: dict[str, str] | None = None


def unread_env_candidates(command: str) -> dict[str, frozenset[str]]:
    """候補 → その候補の前置きの代入のうち、値を静的に読めなかったもののキー (v0.30.3)。

    `AWS_PROFILE=$(echo prod) aws ...` / `AWS_PROFILE=$P aws ...` の aws に {"AWS_PROFILE"} を返す。
    この代入は値を検証の env に入れない (hook の env で照合する。0.29.10) が、実際の CLI は代入した値で
    動くので、hook の env の値をディレクトリ単位の固定とみなせない (`core/dispatcher.py` の `_pinned`)。
    後ろに同じキーへの静的な代入があれば外す (`AWS_PROFILE=$(z) env AWS_PROFILE=dev aws ...`)。
    同じキーの素の参照だけで、値が hook の env の値のままの代入 (`AWS_PROFILE=${AWS_PROFILE:-dev} aws ...`) は
    含めない (v0.36.5。`_keeps_launch_value`。コマンドのほかの場所でそのキーの名前を使わないときだけ。
    `_self_reference_env`)。キーは identity env に絞らない (呼び出し側が service ごとに絞る)。
    値が読めた代入・代入の無い候補は含めない。同じ文字列の候補が別の前置きで現れるときはキーの和を返す (呼び出し側は上書きされた側に
    倒す)。読みは `extract_candidate_readings` と同じ。
    """
    global _UNREAD_ENV_SEEN, _SELF_REFERENCE_ENV
    saved = _UNREAD_ENV_SEEN, _SELF_REFERENCE_ENV
    seen: dict[str, set[str]] = {}
    _UNREAD_ENV_SEEN = seen
    _SELF_REFERENCE_ENV = _self_reference_env(command)
    try:
        extract_candidate_readings(command)
    finally:
        _UNREAD_ENV_SEEN, _SELF_REFERENCE_ENV = saved
    return {cand: frozenset(keys) for cand, keys in seen.items()}


# `sudo_env_candidates` が分解の間だけ立てる記録先 (候補の文字列 → 記録の集合)。None なら記録しない。
_SUDO_ENV_SEEN: dict[str, set[tuple]] | None = None
# `sudo_env_candidates` の記録の値のうち、値を静的に読めなかった代入 (`sudo AWS_PROFILE=$(cat .p) aws ...` /
# `sudo env $(cat .env) aws ...` の `UNKNOWN_ENV`) に入れる印 (v0.36.12。`core/dispatcher.py` の `_sudo_verify_envs`)。
# NUL 1 文字の値はシェルの引数に入らない (`$'\0'` などの ANSI-C の値は、読めなかった代入の側) ので、読めた値と重ならない。
# None にしない (記録を並べ替えるときに文字列と比べる)
SUDO_UNREAD_VALUE = "\0"


def sudo_env_candidates(
    command: str,
) -> dict[str, frozenset[tuple[frozenset[str], tuple[tuple[str, str], ...]]]]:
    """候補 → env を消す sudo の後ろで走るとき、その CLI が見る env の記録の集合 (v0.36.11)。

    記録は (sudo が残す起動時の env の名前, CLI に届く代入の (名前, 値) の並び)。CLI が見る env は、hook の env の
    うち残す名前の値に、代入の値を重ねたもの。`sudo aws ...` の aws は (frozenset(), ()) (起動時の env を何も見ない)、
    `sudo AWS_PROFILE=dev aws ...` は (frozenset(), (("AWS_PROFILE", "dev"),))、`sudo --preserve-env=AWS_PROFILE aws ...`
    は ({"AWS_PROFILE"}, ())。`-E` / `--preserve-env` (値の無い形) の sudo だけを通る候補と、sudo の無い候補は
    含めない (`_sudo_kept_env`)。sudo は既定で env を消す (sudoers の env_reset) ので、ディレクトリ単位の固定を
    hook の env で確かめても、その CLI の固定にはならない (`core/dispatcher.py` の `_pinned` が、この env でも
    確かめる)。0.36.10 までは hook の env だけで確かめ、`sudo aws s3 rm ...` を `AWS_PROFILE` の固定で通していた。

    sudo の引数の、自己参照で値が起動時の値のままの代入 (`sudo AWS_PROFILE=$AWS_PROFILE aws ...`。Bash のシェルが
    展開する) は起動時の値を記録する (`_self_reference_env`。`unread_env_candidates` と同じ)。値を静的に読めなかった
    代入 (`sudo AWS_PROFILE=$(cat .p) aws ...` / `sudo AWS_PROFILE=$P aws ...` / 名前も読めない `sudo env $(cat .env) aws ...`
    の `UNKNOWN_ENV`) は、値の代わりに `SUDO_UNREAD_VALUE` を記録する (v0.36.12。`unread_env_candidates` のキーと同じく、
    後ろの sudo が消せば記録から消える)。`env` の引数の、語全体を引用符で包んだ代入 (`sudo env "PATH=$PATH" aws ...`) は
    名前を読めるので、`UNKNOWN_ENV` ではなくその名前に印を付ける (v0.36.13。`_skip_unreadable_env_operands`。
    `unread_env_candidates` のキーは `UNKNOWN_ENV` のまま)。同じ文字列の候補が
    別の経路で現れるときは記録の和を返す (呼び出し側は全部の env で確かめる)。読みは `extract_candidate_readings`
    と同じ。コマンドに `sudo` の綴りが無ければ分解せずに空を返す (候補の頭が sudo になる語は `sudo` の綴りを含む)。
    """
    global _SUDO_ENV_SEEN, _SELF_REFERENCE_ENV
    if "sudo" not in command.replace("\\\n", ""):
        return {}
    saved = _SUDO_ENV_SEEN, _SELF_REFERENCE_ENV
    seen: dict[str, set[tuple]] = {}
    _SUDO_ENV_SEEN = seen
    _SELF_REFERENCE_ENV = _self_reference_env(command)
    try:
        extract_candidate_readings(command)
    finally:
        _SUDO_ENV_SEEN, _SELF_REFERENCE_ENV = saved
    return {cand: frozenset(records) for cand, records in seen.items()}


def _note_chdir(
    candidate: str,
    chdir: bool,
    external: bool,
    reread: bool = False,
    unread: frozenset[str] = frozenset(),
    sudo_env: tuple | None = None,
) -> None:
    """`wrapper_chdir_candidates` / `external_chdir_candidates` / `shell_string_candidates` /
    `unread_env_candidates` / `sudo_env_candidates` の分解中なら候補を記録する。"""
    if sudo_env is not None and _SUDO_ENV_SEEN is not None:
        _SUDO_ENV_SEEN.setdefault(candidate, set()).add(sudo_env)
    if unread and _UNREAD_ENV_SEEN is not None:
        _UNREAD_ENV_SEEN.setdefault(candidate, set()).update(unread)
    if reread and _SHELL_STRING_SEEN is not None:
        _SHELL_STRING_SEEN.add(candidate)
    if chdir and _WRAPPER_CHDIR_SEEN is not None:
        _WRAPPER_CHDIR_SEEN.add(candidate)
    if (
        external
        and _EXTERNAL_CHDIR_SEEN is not None
        and candidate.split(None, 1)[:1]
        and candidate.split(None, 1)[0] in _DIR_COMMAND_NAMES
    ):
        _EXTERNAL_CHDIR_SEEN.add(candidate)
