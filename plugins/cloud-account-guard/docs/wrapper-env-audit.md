# D16: 透過 wrapper × インライン env 伝播の監査

このドキュメントは v0.7.0 (D11) で導入した「行頭インライン env を検証 subprocess に
伝播する」設計について、**透過 wrapper のランタイム semantics と静的解析の乖離**を
網羅的に監査した結果を記録する。コードの分類宣言は
`core/command_parser.py` の `_WRAPPER_ENV_CLASS`、回帰テストは
`tests/test_command_parser.py` の `TestWrapperEnvClassificationGuard` /
`TestWrapperEnvPropagationContract` に対応する。

実装者ガイド本体は [DEVELOPMENT.md](./DEVELOPMENT.md)。本ファイルは D16 の監査記録
(透過 wrapper の分類表・実機根拠・wrapper 追加時のチェックリスト) の正本。

## 背景: なぜ監査したか

D11 は「静的に解析した行頭インライン env = コマンド実行時の env」という前提で、
剥がした `AWS_PROFILE=prod` 等を検証 subprocess (`aws sts get-caller-identity`
など) に渡す。この前提は **透過 wrapper を跨ぐと崩れる**ことが PR #33 の Codex
レビューで連続して露呈した:

- round1: 複合コマンドの per-service 集約で後段 profile を検証せず誤 allow (c542c18)
- round2: 透過 wrapper 跨ぎの env override 漏れ (c731faf, inner-wins)
- round3 とその後の内部バックログ: `sudo` が `-E` 無しに継承 env を **scrub** する挙動を未考慮
  → 「検証は prod / 実行は別アカウント」の false-allow (cd13724, `_sudo_preserves_env`)

懸念は **whack-a-mole 化** — wrapper を足すたびに env 挙動の穴が出るのではないか。
本監査でリスト全体を体系化し、再発防止の guard を入れる。

## wrapper × env 挙動の体系化

判定軸: **pre-wrapper の行頭インライン env が、後続コマンドの実行環境に実際に届くか**。

| wrapper | 実行時の env 挙動 | parser の扱い | 伝播可否 | 根拠 |
|---|---|---|---|---|
| `sudo` (preserve 無し) | 継承 env を **scrub** (root の安全環境にリセット) | pre-sudo env を **破棄** | **不可** → 破棄 | 実機: `PROBE=x sudo env` に PROBE 出ない (sudoers env_reset 既定) |
| `sudo -E` / `--preserve-env` / `--preserve-env=LIST` | 継承 env を保持 (LIST 形式は一部) | pre-sudo env を収集 | 可 | `_sudo_preserves_env` が flag 領域を走査 |
| `time` (shell keyword / `/usr/bin/time`) | 透過 (子プロセスは env 継承) | pre-wrapper env を収集 | 可 | 実機: `PROBE=x time env` / `/usr/bin/time env` に PROBE 出る |
| `nohup` | 透過 (SIGHUP 無視のみ、env は継承) | 収集 | 可 | 実機確認 |
| `command` | 透過 (shell builtin、外部 CLI を env 継承で起動) | 収集 | 可 | 実機: `PROBE=x command env` に PROBE 出る |
| `builtin` | shell builtin **のみ**起動 (外部 CLI を起動しない) | 収集 (無害) | 可 (無害) | service の PATTERNS は外部 CLI のみ match するため `builtin <cli>` は実質発生しない |
| `exec` | 透過 (現プロセスを置換、env 継承) | 収集 | 可 | 実機: `bash -c 'exec env'` に PROBE 出る |
| `npx` | 透過 (node を env 継承で起動 → 対象を起動) | 収集 | 可 | 実機: `PROBE=x npx node -e ...` に PROBE 届く |
| `pnpm exec` / `pnpm dlx` | 透過 (対象を env 継承で起動) | 収集 | 可 | node ランチャ semantics (env filter なし) |
| `mise exec --` | 透過 (mise の env 注入 **に加えて** 継承 env も渡す。mise.toml の `[env]` は前置きの代入や起動時の env より優先して届く。hook は読まない) | 収集 | 可 | 実機: `PROBE=x mise exec -- env` に PROBE 出る |
| `bun x` | 透過 (対象を env 継承で起動) | 収集 | 可 | bun ランチャ semantics |
| `bunx` (v0.32.0) | 透過 (`bun x` の別名。PATH と node_modules/.bin の CLI を引数そのままで起動) | 収集 | 可 | 実機 (bun 1.3.13): `AWS_PROFILE=x bunx gh ...` / `bunx firebase ...` に届く。option は `--bun` / `-p, --package` / `--no-install` / `--verbose` / `--silent` (`bunx --help`)。語を落とすだけで option は読まない |
| `pnpx` (v0.32.0) | 透過 (`pnpm dlx` の別名) | 収集 | 可 | 実機 (pnpm 11.25): `pnpx --help` が `pnpm dlx` の usage を出す。語を落とすだけ |
| `yarn dlx` (v0.32.0) | 透過 (一時の環境に package を入れて bin を起動) | 収集 | 可 | [ref] yarn docs `yarn dlx`:「The binary will run within the current cwd」。開発機の yarn は 1.22 (dlx が無い) で実測できない |
| `npm exec` / `npm exec --` (v0.32.0) | 透過 (local / global の bin か、取ってきた package の bin を起動。PATH は見ない) | 収集 | 可 | 実機 (npm 11): `AWS_PROFILE=x npm exec firebase ...` に届く。`--` の後ろはそのまま渡す。`--` が無いと CLI 名の後ろの `-` で始まる語を npm が自分の option として読む (`npm exec firebase deploy --project p` の firebase は `deploy p` を受け取る) ので、その形は剥がさない |
| `yarn exec` (v0.33.0) | 透過 (PATH と依存の bin の CLI を、コマンドを打ったディレクトリで起動する) | 収集 | 可 | 実機 (yarn 1.22.22 / 2.4.3 / 3.8.7 / 4.9.2。下の「`yarn exec` の実測」): `AWS_PROFILE=x yarn exec ...` は後ろの CLI に届く (yarn 4 は project の `.env.yarn` の値を上に重ねる)。`-` で始まる語の無い引数はどの版もそのまま渡す。CLI 名の後ろに `-` で始まる語があると yarn 1 と yarn 2〜4 で CLI が受け取る引数が割れるので、その形 (引用符で包んだ `'-P'` も、`--` も) は剥がさない。`yarn exec -- <CLI>` はどの版も `--` の後ろをそのまま渡す (下の表) が、`--` を含む形は一律に剥がさない (`_WRAPPERS_TAKE_LATER_OPTIONS` / `_WRAPPERS_TAKE_LATER_QUOTED_OPTIONS`)。CLI 名の位置に `=` を含む語 (`yarn exec AWS_PROFILE=x aws ...`。どの版も aws を起動しない) も剥がさない (`_WRAPPERS_NAME_WITHOUT_ASSIGNMENT`) |
| `pnpm <CLI 名>` / `yarn <CLI 名>` (v0.32.0) | 透過 (同名の script が無ければ CLI を起動。yarn は node_modules/.bin の bin だけを起動し、PATH の CLI は起動しない) | 収集 | 可 | 実機 (pnpm 11.25 / yarn 1.22): `AWS_PROFILE=x pnpm gh ...` / `yarn firebase ...` に届く。同名の script があればそちらが走る。yarn は package.json のあるディレクトリで起動する。yarn 1.22 の `yarn gh pr list` (依存に無い) は `Command "gh" not found` で止まる。yarn 1 は CLI 名の後ろに `--` があると、`--` より前の語を自分の option として読み、`--` を落として残りを渡す (1.22 で実測: `yarn firebase deploy -- --project p` は `deploy --project p`、`yarn firebase deploy --project p -- x` は `deploy x`) ので、後ろに `--` の語があれば剥がさない (`_BIN_RUNNERS_REWRITE_DOUBLE_DASH`)。pnpm (8〜11 で実測) は `--` も前の語もそのまま渡す。名前が `_BIN_RUNNER_NAMES` (services の CLI 名と検証の対象外の CLI 名) のときだけ剥がす |
| `mise exec [TOOL@VERSION...] --` / `mise x [...] --` (v0.32.0) | 透過 (mise の env 注入に加えて継承 env も渡す。mise.toml の `[env]` は前置きの代入や起動時の env より優先して届く。hook は読まない) | 収集 | 可 | 実機 (mise 2026.9): `AWS_PROFILE=x mise exec node@20 -- gh ...` / `mise x -- gh ...` に届く。解決できない tool の名前があっても警告して後ろを起動する。`--` が無いと起動しない (`[-- COMMAND]` が無いエラー)。`--` の前に option があれば剥がさない |
| `env` (オプション無し: `env FOO=bar cmd`) | 継承 env + 指定 `KEY=VAL` を渡す | 剥がして collect (pre/post 両方)。名前=値と読めない引数 (`$` か backtick を含む語。`env $(cat .env \| xargs) cmd`) は飛ばし、「どの env を変えたか決められない」印を付ける (v0.36.10。照合は hook の env と読めた代入、固定とはみなさない。飛ばさない読み (0.36.9 の読み) も並べて照合する) | 可 (読めない引数の値は照合に入らない) | POSIX env。実機 (bash 3.2 / zsh -f): `env $(cat .env \| xargs) aws ...` の aws は `.env` の値を受け取る |
| `env -i [...]` | 環境を **空にリセット**してから起動 | **剥がさない** (opaque) | 不可 → スキップ | 実機: `PROBE=x env -i env` に PROBE 出ない |
| `env -u NAME [...]` | NAME のみ **unset** | **剥がさない** (opaque) | 不可 → スキップ | POSIX env |
| `env -- [...]` | flag 終端 (以降を素の env で起動) | **剥がさない** (opaque) | スキップ (安全側) | parser は `-` 始まりトークンで env strip を中止 |
| `timeout DURATION cmd` | 透過 (env 継承) | 収集。DURATION も消費 | 可 | GNU coreutils timeout(1) |
| `nice [-n N] cmd` | 透過 (env 継承) | 収集 | 可 | ローカル man page nice(1) |
| `stdbuf -o L cmd` | 透過 (env 継承。`LD_PRELOAD` 系を**追加**するだけ) | 収集 | 可 | ローカル man page stdbuf(1) |
| `setsid cmd` | 透過 (新セッションで起動、env は継承) | 収集 | 可 | util-linux setsid(1) |
| `caffeinate [-disu] cmd` | 透過 (env 継承) | 収集 | 可 | ローカル man page caffeinate(8) |
| `watch -n N cmd` | 透過 (`sh -c` 経由で繰り返し起動、env は継承) | 収集 | 可 | procps-ng watch(1) |
| `xargs [opts] cmd` | 透過 (env 継承。引数のみ stdin 由来) | 収集 | 可 | ローカル man page xargs(1) |

(実機 probe は darwin / bash / mise 2.x / node 25 で 2026-06 に確認。詳細は本監査の
コミットメッセージ参照。)

### `yarn exec` の実測 (v0.33.0)

2026-11 に darwin / node 24 で、yarn 1.22.22 と yarn 2 以降 (2.4.3 / 3.8.7 / 4.9.2。corepack で取得) を流した。
PATH の dir と依存の bin に、受け取った引数・作業ディレクトリ・`AWS_PROFILE` を記録する偽の CLI (`x`) を置き、
package.json のある dir (`proj`) から打った。yarn 2 以降は空の `yarn.lock` を置いて `yarn install` した後に流した。
`[a][b]` は CLI が受け取った引数の 1 つずつ。

| 打った形 | yarn 1.22 | yarn 2.4 / 3.8 / 4.9 |
|---|---|---|
| `yarn exec x deploy --project p` | `[deploy]` | `[deploy][--project][p]` |
| `yarn exec x deploy -- --project p` | `[deploy][--project][p]` | `[deploy][--][--project][p]` |
| `yarn exec x deploy --project p -- x` | `[deploy][x]` | `[deploy][--project][p][--][x]` |
| `yarn exec -- x deploy --project p` | `[deploy][--project][p]` | 同じ |
| `yarn exec x -h` | 引数なし (`-h` を yarn が読む) | `[-h]` |
| `yarn exec x --version` | x を起動しない (yarn の版を出す) | `[--version]` |
| `yarn exec x deploy '-P' p` / `deploy --project=p` / `-- deploy` / `deploy --` | `-` で始まる語が消える (`'-P' p` は次の `p` も消え、4 つとも `[deploy]`) | そのまま |
| `yarn exec x pr list` / `help` / `version` / `run exec add` | そのまま | そのまま |
| `yarn exec x deploy 'a;b'` / `'$HOME'` / `'*'` / `''` / `"a -- b"` / `'~'` / `'{a,b}'` / `'2>&1'` / `'#x'` / `` '`echo hi`' `` / `-` | そのまま (展開・分割しない) | そのまま |
| `yarn exec 'x' deploy` | `[deploy]` | 同じ |
| `yarn exec 'x pr list'` / `yarn exec x\ a b` | 「Couldn't find the binary」で止まる | 2.4 は止まる。3.8 / 4.9 は CLI 名の語をシェルのコードとして読み、`x [pr][list]` / `x [a][b]` |
| `yarn exec 'x one;x two' y` / `yarn exec x\;x y` | 止まる | 2.4 は止まる。3.8 / 4.9 は 2 回起動する (`x [one]` と `x [two][y]` / `x` と `x [y]`) |
| `yarn exec 'AWS_PROFILE=zz x' deploy` | 止まる | 2.4 は止まる。3.8 / 4.9 は `AWS_PROFILE=zz` で x を起動する |
| `yarn exec AWS_PROFILE=zz x deploy` | 止まる | 2.4 は止まる。3.8 / 4.9 は代入だけを実行して x を起動しない |
| `AWS_PROFILE=zz yarn exec x deploy` | `AWS_PROFILE=zz` で起動 | 同じ。4.9 は project に `.env.yarn` (`AWS_PROFILE=fromfile`) があると、前置きの代入より `.env.yarn` の値が勝つ (`fromfile`)。2.4 / 3.8 は `.env.yarn` を読まない |
| `proj/sub` で `yarn exec x deploy` | 作業ディレクトリは `proj/sub` | 同じ |
| package.json の外で `yarn exec x deploy` | 打ったディレクトリで起動 | project が無いので止まる |
| `yarn exec cd sub` | 子のプロセスで走る (打ったシェルは移動しない) | 同じ |

hook の扱い: 空白で分けた語に `-` で始まる語の無い形だけを剥がす (表の「そのまま」の行のうち、`-` 単独と、`"a -- b"` のように引用符の中の空白の後ろに `-` を置いた語を含む形は剥がさない)。版で CLI が受け取る引数が割れる形
(`-` で始まる語を CLI 名の後ろに置いた形。語の頭の引用符・`\`・`$` を外して探す) は剥がさない。CLI 名の語に
空白やシェルの記号を含む形 (yarn 3 / 4 だけが実行する) は、hook がその語を CLI 名と読まないので候補にならない。
CLI 名の位置に `=` を含む語を置いた形 (`yarn exec AWS_PROFILE=zz x ...`) は、どの版も x を起動しないので剥がさない
(`_WRAPPERS_NAME_WITHOUT_ASSIGNMENT`。剥がすと `npx AWS_PROFILE=zz x ...` と同じく x を代入の値で照合し、シェル経由の
wrapper の中では後ろの段の CLI にも代入の値を継ぐ)。yarn 4 の `.env.yarn` は読まない (README の守らない範囲)。

参考: `yarn <CLI 名>` (依存の bin) も同じ方法で測ると、作業ディレクトリは yarn 1.22 が package.json のある
ディレクトリ (`proj/sub` から打っても `proj`)、yarn 2.4 / 3.8 / 4.9 は打ったディレクトリ (`proj/sub`) だった。
4.9 は `.env.yarn` の値を `yarn <CLI 名>` の CLI にも渡す (前置きの代入より優先)。

### v0.9.0 追加分の根拠と未確認事項

上表の下 7 行は v0.9.0 で透過 wrapper に追加した。`nice` / `stdbuf` /
`caffeinate` / `xargs` は**開発機にインストール済みの man page から option 表を
逐語確認**した。`timeout` / `setsid` / `watch` は開発機 (darwin) に man page が
無く、GNU coreutils / util-linux / procps-ng の公式リファレンス記述に基づく。

option 表を取り違えた場合の劣化方向は**片側だけ**である点に注意:

- 値を取る flag の登録漏れ → 値トークンで剥がしが止まり、セグメントが不透明なまま
  残る = **v0.8.0 と同じ「検証スキップ」に戻るだけ**
- bool flag を値付きとして誤登録 → 次のトークン (CLI 名) を食って同じく検証スキップ

どちらも誤 deny にはならず、既存の lenient 方針の範囲に収まる。逆に言えば
**取り違えても静かに検証が消える**ので、`watch` / `timeout` / `setsid` を実際に
使う環境で挙動が怪しいときは `_WRAPPER_FLAGS_WITH_VALUE` の該当エントリを
実機の `--help` と突き合わせること。

`ionice` は「cloud CLI と組み合わせる現実的な形が確認できず、開発機で man page も
参照できない」ため**追加していない** (推測で allow-list を広げない方針)。

## 伝播してよい env / 保守的にスキップすべき経路の方針

### 1. passthrough wrapper — 伝播してよい

`time` / `nohup` / `command` / `builtin` / `exec` / `npx` / `pnpm exec` /
`pnpm dlx` / `mise exec --` / `bun x` (v0.32.0 から `bunx` / `pnpx` / `yarn dlx` / `npm exec` /
`mise x` / tool の指定つきの `mise exec` / CLI 名の前の `pnpm` と `yarn` も、v0.33.0 から `yarn exec` も) は継承 env を素通すため、pre-wrapper の
インライン env を収集して検証 subprocess に渡す (D11 本来の意図どおり)。
`_WRAPPER_ENV_CLASS` で `"passthrough"` と宣言する。

### 2. conditional_scrub wrapper — フラグ依存、既定はスキップ側

`sudo` のみ。`-E` / `--preserve-env` / `--preserve-env=LIST` があれば継承 env を
保持するので伝播してよいが、無ければ scrub するので **pre-sudo env を破棄する**
(`_normalize_segment` の補正)。`--preserve-env=LIST` のリスト内容や sudoers の
`env_keep` / `env_reset` まで静的には不可知なので、**preserve 指定があれば保守的に
伝播を許す** (保持しすぎ方向は誤 deny を増やすだけで安全側)。

例外 (v0.36.5): 同じキーの自己参照の代入 (`AWS_PROFILE=${AWS_PROFILE:-dev}`) を起動時の値のままと読むかの
判定では、保持と読むと印が外れる側になり、安全な向きが逆になる。そこでは `--preserve-env=LIST` を scrub に
数える (`_sudo_preserves_env(..., whole_env=True)`。LIST の外は scrub される。LIST の中身は読まない)。

例外 (v0.36.11): 期待値が未登録の service のディレクトリ単位の固定 (`dispatcher._pinned`) は、hook の env に
加えて、sudo の後ろで CLI が見る env (`--preserve-env=LIST` の名前の hook の env の値 + sudo の引数の代入) でも
確かめる (`command_parser.sudo_env_candidates`。LIST の中身を読む。束ねた `-nE` は `-E` と読む)。固定とみなすのを
減らす向きにしか働かないので、上の伝播 (検証に渡す env) と、自己参照の代入の印は変えない。

例外 (v0.36.12): 期待値を登録した service の照合 (`dispatcher._sudo_verify_envs`) も、hook の env (と行頭の代入) での
照合が通ったときに、同じ記録 (`sudo_env_candidates`) ごとに、照合の env の identity の変数 (`IDENTITY_ENV_VARS` /
`IDENTITY_ENV_PREFIXES`。`HOME` を除く) を、sudo が残す名前の hook の env の値と CLI に届く代入の値に置き換えた env
でも照合する。照合を足すだけ (AND) なので、旧 deny は残る。identity でない変数 (`PATH` など) と `HOME` は置き換えない
(macOS の既定の sudoers は `HOME` を残す。Linux の root の `HOME` の設定は hook から読めない)。sudo の後ろの env が
ある target は成功 cache を読まず書かず、この env の不一致では自動切替しない。CLI が見る値を決められない記録は照合を
足さない側に倒す: sudo の引数の値を読めない代入 (記録の値が `SUDO_UNREAD_VALUE` の印) は、その名前を hook の env の値の
まま照合し、名前も読めない env の引数 (`UNKNOWN_ENV` の印) と、残す名前に展開がある `--preserve-env=LIST` の記録は
env を作らない。env の引数のうち語全体を引用符で包んだ代入 (`sudo env "PATH=$PATH" aws ...`) は名前を読めるので、
記録では `UNKNOWN_ENV` ではなくその名前の印になる (v0.36.14。二重引用符の中でも語を分ける `@` の展開と zsh の
`${=x}` / `${(s: :)x}` などは名前を読めない語のまま。固定の判定に使う `unread_env_candidates` の印は `UNKNOWN_ENV` のまま)。

### 3. env のリセット系 — wrapper として剥がさない (opaque)

`env -i` / `env -u NAME` / `env --` は **透過 wrapper として剥がさない**。剥がして
後続を裸のコマンド扱いにすると「実行は空/縮小環境 / 検証は親環境」の非対称が生じ、
本来 deny すべきケースを誤って検証スキップしてしまう。剥がさず opaque のまま残すと、
セグメント (`env -i aws ...`) は service の PATTERNS (`^aws\b`) に match せず、検証
自体がスキップされる。これは「静的解析不能なら検証しない (= allow 相当)」という
既存ポリシー (`bash -c`/`eval` と同じ) に合致する。

### スキップに倒すと安全側である理由 (誤 deny 回避ポリシーとの整合)

cloud-account-guard の方針は **誤 allow より誤 deny を回避** (ログイン済みなら通す)。
env を伝播しない方向に倒したとき:

- **env を破棄 (sudo scrub)**: pre-sudo の代入を渡さず、検証は hook の env (と sudo の引数の代入) で走る。
  期待値を登録した service は、加えて sudo が消した後の env でも照合する (v0.36.12。上の例外。`HOME` は消さない)。
  - ログイン済み & hook の env でアカウント一致 → allow (誤 deny にならない)
  - 不一致 / 未ログイン → deny (安全側。false-allow を防ぐ本来の目的)
- **検証スキップ (env -i 等)**: そのセグメントは検証されず素通り (allow 相当)。
  - これは「静的解析できない経路は検証しない」既存ポリシーと同じ譲歩。env -i で
    環境を空にして cloud CLI を叩く運用は稀で、叩いても CLI 側が credentials を
    見つけられず失敗するため実害は限定的。

いずれも **「検証 env = 実行 env」を保てない経路では、誤った env で検証を通すより
保守的に倒す**という一貫した判断。誤 allow (未承認アカウントで mutating 実行) だけは
確実に避ける。

## 結論: 現リストは健全。再設計は不要

`sudo` の scrub 補正で、現行 wrapper リストの env 挙動はすべて正しく分類・処理
されている。**sudo が唯一の conditional_scrub であり、env -i/-u/-- が唯一の reset
形式で、どちらも対応済み**。残る passthrough wrapper は実機で env 素通しを確認済み。

過剰な再設計 (例: 全 wrapper を allow-list 化 / 汎用 scrub 検出) は誤 deny を増やす
リスクがあり、誤 deny 回避ポリシーに反するため **採用しない**。代わりに、再発防止の
**分類 guard** (`_WRAPPER_ENV_CLASS` + テスト) を入れて、将来の wrapper 追加時に
env 挙動の分類を機械的に強制する。

## wrapper flag 表の全件監査 (v0.9.0 / PR #48 Codex P1 x2 を受けて)

env 挙動とは**別軸**の監査。「その flag が次の token を消費するか」を取り違えると、
コマンド本体を見失って**検証がまるごと消える**。実際に 2 件の取り違えが
**逆方向に 1 つずつ**出た (optional を必須扱い / 必須を bool 扱い)。

### 3 分類

| 分類 | 挙動 | 実装 |
|---|---|---|
| 値を取らない | 次の token を消費しない | どちらの集合にも載せない |
| **必須**引数 | 分離形も `=` 形も値を取る | `_WRAPPER_FLAGS_WITH_VALUE` |
| **optional** 引数 | **`=` 形 (long) / 引っ付け形 (short) でのみ**値を取る。bare 形は消費しない | `_WRAPPER_FLAGS_OPTIONAL_VALUE` |

`--key=value` 形は登録の有無に関わらず 1 トークンで消費されるが、**短縮 option の
連結 (`-vk 1` / `-k1`) は登録が要る**。POSIX/GNU の慣行では `-abc` は `-a -b -c` と
等価で、連結の途中で値を取る option に当たったら**それ以降が値**になる
(`-k1` の `1`)。文字が尽きていれば**次のトークンが値**になる (`-vk 1` の `1`)。
GNU は「long option の必須引数は短縮形でも必須」と明記している。連結を分解しないと
`timeout -vk 1 5 cmd` の `-k` の値を取り逃し、`5` を DURATION と取り違えて
コマンドを見失う。

**flag 消費の実装は `_parse_wrapper_flags` の 1 つだけ**。「剥がす」「特定 flag が
あるか」「その値は何か」「終端 option か」の 4 用途がすべてここを通る。用途ごとに
走査を書くと消費規則が食い違う (実際に連結の取り逃しがこの形で起きた)。

### 監査結果 (出所付き)

`[local]` = 開発機の man page を逐語確認 / `[ref]` = 上流の公式リファレンス記述のみ。

| wrapper | 必須引数として登録 | 出所 | 備考 |
|---|---|---|---|
| `sudo` | `-u -g -U -p -C -D -h -r -t -T -R -a` + long 形 | [local] sudo(8) | `-C num` `-D dir` `-g group` `-h host` `-p prompt` `-R dir` `-T timeout` `-u user` `-U user` を synopsis で確認。`-a`/`-r`/`-t` は Linux 版 |
| `time` | `-o` (+ GNU `-f`) | [local] time(1) | `time [-al] [-h \| -p] [-o file] utility` |
| `exec` | `-a` | [local] bash(1) | `exec [-cl] [-a name] [command [arguments]]` |
| `command` | (なし) | [local] bash(1) | `command [-pVv]` — 値を取る flag は無い。`-v`/`-V` は別扱い (存在確認) |
| `nice` | `-n` (+ GNU `--adjustment`) | [local] nice(1) | `nice [-n increment] utility` |
| `stdbuf` | `-i -o -e` + long 形 | [local] stdbuf(1) | `stdbuf [-e bufdef] [-i bufdef] [-o bufdef] [command]`。bufdef は `L`/`B` 等**非数値** |
| `caffeinate` | `-t -w` | [local] caffeinate(8) | `caffeinate [-disu] [-t timeout] [-w pid] [utility ...]` |
| `xargs` | `-E -I -J -L -n -P -R -S -s` | [local] xargs(1) | BSD/macOS man が**分離形で値を取ると明記**している短縮形のみ |
| `timeout` | `-s --signal -k --kill-after` | [ref] GNU coreutils | 開発機に man 無し。SIGNAL は非数値 (`KILL`) なので登録が必須 |
| `npx` | `-p --package -c --call --node-options --node-arg` | [ref] npx | 開発機に npx 無し。**v0.8.0 から存在**するので削除すると検証が新たに失われる |
| `watch` | **(空)** | — | 開発機に man 無し。値付き option の値は**すべて数値**なので下の安全網に委ねる |
| `setsid` | (なし) | [ref] util-linux | `-c/--ctty` `-f/--fork` `-w/--wait` のみで値を取る flag が無い |

**optional 引数として登録**: `xargs` の `--replace` / `--eof` / `--max-lines`
([ref] GNU findutils: `--replace[=R]` / `--eof[=eof-str]` / `--max-lines[=max-lines]`)。
短縮の `-i[R]` / `-l[N]` は引っ付け形でのみ値を取るので bool 扱いで正しい。

### xargs の全 option 分類 (GNU + BSD)

xargs だけは**完全列挙**する。piecemeal に足すと同じ穴が繰り返し出るため。
**値が数値か非数値かを併記**するのが要点 — 数値は `_ARG_LIKE_RE` の安全網が拾うので
登録漏れが致命傷にならないが、**非数値は安全網が効かないので登録が必須**。

| option | 分類 | 値 | 出所 |
|---|---|---|---|
| `-0` / `--null` | 値なし | — | [local] xargs(1) |
| `-a FILE` / `--arg-file=FILE` | **必須** | **非数値** | [ref] GNU `xargs --help` 逐語 (外部レビュー環境で確認) |
| `-d CHAR` / `--delimiter=CHARACTER` | **必須** | **非数値** | [ref] 同上 |
| `-E END` | **必須** | **非数値** | [local] xargs(1) |
| `-e[END]` / `--eof[=END]` | optional | 非数値 | [ref] GNU findutils |
| `-I R` | **必須** | **非数値** | [local] xargs(1) |
| `-i[R]` / `--replace[=R]` | optional | 非数値 | [ref] GNU findutils |
| `-J replstr` | **必須** | **非数値** | [local] xargs(1) (BSD 固有) |
| `-L N` | **必須** | 数値 | [local] xargs(1) |
| `-l[N]` / `--max-lines[=N]` | optional | 数値 | [ref] GNU findutils |
| `-n N` / `--max-args=N` | **必須** | 数値 | [local] xargs(1) |
| `-P N` / `--max-procs=N` | **必須** | 数値 | [local] xargs(1) |
| `-p` / `--interactive` | 値なし | — | [local] xargs(1) |
| `--process-slot-var=VAR` | **必須** | **非数値** | [ref] GNU findutils |
| `-R replacements` | **必須** | 数値 | [local] xargs(1) (BSD 固有) |
| `-r` / `--no-run-if-empty` | 値なし | — | [local] xargs(1) |
| `-S replsize` | **必須** | 数値 | [local] xargs(1) (BSD 固有) |
| `-s N` / `--max-chars=N` | **必須** | 数値 | [local] xargs(1) |
| `--show-limits` | 値なし | — | [ref] GNU findutils |
| `-t` / `--verbose` | 値なし | — | [local] xargs(1) |
| `-o` | 値なし | — | [local] xargs(1) (BSD 固有) |
| `-x` / `--exit` | 値なし | — | [local] xargs(1) |
| `--help` / `--version` | 終端 | — | [local 実機] `xargs --help` |

`-a` / `-d` は当初「開発機の man (BSD) に無く裏が取れない」として**登録を見送って
いた**が、その判断を報告で開示したところ外部レビューが GNU `xargs --help` の逐語を
提示してくれたため登録に切り替えた。BSD xargs にはこの 2 つが存在しないので、
登録しても BSD 側の短縮形と衝突しない。**裏が取れないものを黙って落とさず開示する
運用が、そのまま解消につながった実例**。

### 他 wrapper の非数値必須引数の再確認

xargs と同じ穴 (非数値の必須引数の取り逃し) が無いか、参照元で再確認した結果:

| wrapper | 非数値の必須引数 | 状態 |
|---|---|---|
| `timeout` | `-s/--signal SIGNAL` | 登録済み。他は `-k` (数値) と bool のみで**全 option 列挙済み** |
| `watch` | **無し** | 値を取るのは `-n/--interval` `-q/--equexit` (いずれも数値) と `-d[=permanent]` (optional) だけ。**全て安全網でカバー**されるため表は空のままで正しい |
| `setsid` | **無し** | `-c/--ctty` `-f/--fork` `-w/--wait` のみ (値を取る option 自体が無い) |
| `time` | `-o FILE` / `-f FORMAT` | 登録済み。他は bool のみ |
| `nohup` | **無し** | POSIX の `nohup utility [args]`。option を取らない |
| `command` | **無し** | `command [-pVv]` (bash(1) 逐語)。値を取る option 無し |
| `exec` | `-a name` | 登録済み。他は `-c` `-l` の bool のみ (bash(1) 逐語) |
| `npx` | `--package` `-c/--call` `-w/--workspace` | `-w/--workspace` を今回追加 (`npx --help` 逐語)。npm のグローバル option は開集合で列挙不能 (下記に開示) |
| `sudo` / `nice` / `stdbuf` / `caffeinate` | 登録済み | ローカル man page で全 option 確認済み |

## 不変条件: シェル構文を見る経路は共有機構を必ず通す

**2 ラウンド続けて「片方の経路が仕組みを持っているのに、もう片方が使っていない」
型の不具合が出た** (R5 = 算術文脈、R6 = クォート状態)。しかも R6 の失敗は質が悪く、
検証がスキップされるのではなく**本文行が引数として解釈され、承認されていない
既定 profile で走るコマンドが「許可された profile」として検証を通って**いた。

そこで次を**不変条件**とする:

> **シェル構文 (`<<` / `((` / 演算子 / 括弧 / リダイレクト等) を新しく見る経路を
> 足すときは、`_skip_opaque()` を必ず通すこと。**
> `_skip_opaque` は quote / `$(...)` / バッククォート / 算術評価 `(( ... ))` を
> 1 領域として飛ばす唯一の判定で、内部で `_arithmetic_span()` を呼ぶ。

この不変条件は `TestQuoteStateIsSharedAcrossAllPaths` が**振る舞いで**守る —
クォート内に置いた構文もどき (`&&` / `<<X` / `((` / `#` ほか) が、どの経路でも
構文として解釈されないことを一括で表明している。新しい経路が共有機構を通していな
ければ、この表が落ちる。

### シェル構文を見る全経路 (棚卸し)

| 経路 | 見る構文 | クォート状態 | 算術文脈 | 状態 |
|---|---|---|---|---|
| `split_on_operators` | 演算子 / heredoc / コメント | `_skip_opaque` | 経由 (`_skip_opaque`) | ✅ 共有 |
| `_strip_heredoc_bodies` | heredoc 開始 | `_skip_opaque` | 経由 | ✅ 共有 (R6 で是正) |
| `_has_unbalanced_closer` | `(` `)` `{` `}` の均衡 | `_skip_opaque` | 経由 | ✅ 共有 (R6 で是正) |
| `_strip_leading_syntax` | `(` `{` `!` / 予約語 / リダイレクト | `_WORD_TOKEN_RE` | `_arithmetic_span` | ✅ 共有 |
| `_drop_wrapper_flags` / `_has_flag` / `_flag_argument` / `_wrapper_terminates` / `_command_is_query` | option トークン | `_WORD_TOKEN_RE` / `_VALUE_TOKEN_RE` | 該当なし | ✅ quote 対応 |
| `_scan_heredoc_word` | delimiter の word | **自前** (word の定義そのもの) | 該当なし | ⭕ 意図的に独立 |
| `_assignment_value_end` (`_parse_leading_env`。v0.29.10) | env 代入値の終端 | `_skip_opaque` (`(` だけは 1 文字。値の中の `((` を算術評価と読まない) | 経由 (`$((` は `$(` として 1 領域) | ✅ 共有 |
| `_scan_value_end` (`_parse_leading_env` の 0.29.9 の読み・dynamic の判定、`_strip_command_path`) | 値に `$(` / backtick があるか・0.29.9 の値の終端 | 自前 + `$(`/backtick で停止 | 該当なし | ⭕ 意図的に独立 (0.29.9 の読みの再現。構文走査ではない) |
| `cli_options.strip_leading_options` / `find_context_options` | option トークン | `shlex.split` | 該当なし | ✅ quote 対応 |
| `dispatcher._match_service` / `_is_readonly` 等 | (正規化済み候補への regex) | 該当なし | 該当なし | ⭕ シェル構文を見ない |

⭕ の 3 つは「構文の探索」ではなく「その構文自身の定義」または「値の走査」なので
共有対象外。それ以外は**すべて共有機構を通っている**。

### `((` の解釈は 1 箇所に集約する

`((` が「算術評価」なのか「入れ子の subshell」なのかを**経路ごとに推測すると必ず
食い違う**。v0.9.0 開発中に実際、`split_on_operators` は算術として保護している
のに `_strip_leading_syntax` はただの括弧として剥がしており、`(( gh ))` が `gh` に
正規化されて**実行されないコマンドで誤 deny**していた (bash は算術式として変数を
評価するだけで CLI を起動しない)。

判定は `_arithmetic_span()` **のみ**が行う。現在この関数を共有している経路:

| 経路 | 用途 |
|---|---|
| `_skip_opaque` | 算術領域を 1 領域として飛ばす (下の 3 経路はここを経由する) |
| `split_on_operators` | 算術内の `<<` を左シフトとして扱う (heredoc と誤認しない) |
| `_strip_heredoc_bodies` | 同上 (セグメント内の再スキャン時) |
| `_has_unbalanced_closer` | 括弧の均衡計算から算術領域を除く |
| `_strip_leading_syntax` | 算術コマンドの括弧を**剥がさない** (候補にしない) |

`_strip_trailing_syntax` は「開き括弧と対応しない閉じ括弧だけを落とす」規則なので、
括弧が均衡している算術コマンドには作用しない (整合済み)。
`$(( ... ))` は `$(` の subshell 追跡側で保護される。
**新しく `((` を見る経路を足すときは、必ず `_arithmetic_span` を呼ぶこと。**

### heredoc delimiter はシェルの 1 語として解決する

`man 1 bash` Here Documents 節の逐語:「If any characters in word are quoted, the
delimiter is the result of quote removal on word」。つまり word は**隣接する断片の
連結**で、`E"OF"` も `"EO"F` も `EOF` に解決される。断片の先頭だけを読むと
delimiter を読み違え、一致する行が現れないまま**後続コマンドを本文として飲み込む**
= 検証が消える。

解決できる word 形 (すべて `EOF` に解決):

| 書き方 | 種別 |
|---|---|
| `EOF` | bare |
| `'EOF'` | single quote |
| `"EOF"` | double quote |
| `\EOF` | backslash |
| `E"OF"` / `E'OF'` / `"EO"F` / `EO'F'` | **混在 (断片の連結)** |
| `E\OF` | 途中の backslash |
| `$'EOF'` / `$'E\\x4fF'` / `$'E\\117F'` | ANSI-C quoting (**エスケープを展開**してから delimiter にする) |

ANSI-C quoting `$'...'` は `man 1 bash` QUOTING 節の逐語表に従って展開する:
`\\a` `\\b` `\\e` `\\E` `\\f` `\\n` `\\r` `\\t` `\\v` `\\\\` `\\'` `\\"` `\\?` /
`\\nnn` (8 進 1-3 桁) / `\\xHH` (16 進 1-2 桁) / `\\uHHHH` (1-4 桁) /
`\\UHHHHHHHH` (1-8 桁) / `\\cx` (control-x)。展開せず literal のまま使うと
`<<$'E\\x4fF'` の terminator (実際は `EOF`) を見つけられず本文が伸び続ける。
**解釈できないエスケープが 1 つでもあれば delimiter を確定させない**。

クォートが閉じない / エスケープを解釈できない等で解決できないときは **heredoc と見なさない**
(本文行が候補になる = 過剰検証側)。terminator が実在するときだけ本文として
畳む規律とあわせて、「delimiter を読み違えて検証が消える」経路を塞いでいる。

### 引数の実行経路 (シェル経由 or 直接 exec)

wrapper が引数列を **`sh -c` に渡すか、直接 exec するか**で、クォートの扱いが
真逆になる。シェル経由の wrapper はクォート内が**コマンド文字列**なので剥がして
解析しないと `watch 'gh pr create'` が検証されない。直接 exec の wrapper では
クォート塊は「空白入りのコマンド名」なので、剥がすと**実行されないコマンド**で
誤 deny する。

| wrapper | 実行経路 | 出所 |
|---|---|---|
| `watch` (既定) | **シェル経由** (`sh -c`) | [ref] procps-ng `watch --help`: `-x, --exec` = 「pass command to exec instead of `sh -c`」= 既定は sh -c |
| `watch --exec` / `-x` | 直接 exec | [ref] 同上 |
| `sudo -s` / `--shell` / `-i` / `--login` | **シェル経由** | **[local man]** sudo(8):「If a command is specified, it is passed to the shell for execution via the shell's -c option」 |
| `sudo` (それ以外) | 直接 exec | [local man] sudo(8) |
| `npx -c` / `--call` の**値** | **シェル経由** | **[local 実機]** `npx --help` の usage 行 `npm exec -c '<cmd> [args...]'` |
| `npx` (それ以外) | 直接 exec | [local 実機] `npx --help` |
| `timeout` / `nice` / `stdbuf` / `setsid` / `caffeinate` / `xargs` / `time` / `nohup` / `env` / `command` / `exec` | 直接 exec | [local man] いずれも synopsis が `utility [argument ...]` 形 |

シェル経由の wrapper では、クォート内が**複合コマンド**のこともある
(`watch 'gh pr create && aws s3 rm x'`)。`extract_candidates` はクォートを剥がした
結果を**もう一度セグメント分割**して各段を候補にする。

`npx -c '<cmd>' <positional>` の positional は npm では package spec 扱いで実行され
ない**はず**だが、その意味論の裏が取れていない。取りこぼしで検証が消えるより
過剰検証側が安全なので、`-c` の値と残りの引数列の**両方**を候補として返している。

### 終端 option (表示して終了する option)

`--help` / `--version` 付きで呼ばれた wrapper は**後続コマンドを実行しない**。
剥がすと「実行されないコマンド」で検証が走り、誤 deny する
(`watch --help gh pr create` → `gh pr create` として deny)。誤 deny は本 plugin が
最も避けたい離脱要因なので、終端 option を検出したら wrapper を剥がさない。

| wrapper | 終端扱い | 出所 |
|---|---|---|
| `nice` | `--help` `--version` | **[local 実機]** `nice --help` → `nice: -help: invalid nice value` (BSD。エラー終了し utility を実行しない) |
| `stdbuf` | `--help` `--version` | **[local 実機]** `stdbuf --help` → `illegal option -- -` + usage |
| `xargs` | `--help` `--version` | **[local 実機]** `xargs --help` → `unrecognized option '--help'` + usage |
| `npx` | `--help` `--version` | **[local 実機]** `npx --help` → help を表示して終了 |
| `sudo` | `--help` `--version` `-V` | **[local man]** sudo(8) `-h, --help` / `-V, --version`、第 1 synopsis 形 `sudo -h \| -K \| -k \| -V` |
| `caffeinate` | `--help` `--version` | [local man] caffeinate(8) に記載は無いが、未知 option は getopt がエラーにし utility を実行しない |
| `timeout` / `watch` / `setsid` | `--help` `--version` | [ref] 開発機に無く実機確認できない。GNU coreutils / procps-ng / util-linux はいずれも `--help` を "display this help and exit" と記載 |
| `time` / `nohup` / `command` / `exec` | `--help` `--version` | [ref] BSD 版は未知 option としてエラー、GNU/builtin 版は help 表示。**どちらも後続を実行しない** |

**GNU 版は「help を表示して終了」、BSD 版は「不正 option でエラー終了」と挙動は
違うが、後続コマンドを実行しない点は同じ**。開発機で実機確認できた 4 例
(nice / stdbuf / xargs / npx) がいずれもこの結論だったため、同じ慣行に従う
残りにも適用する。

**短縮形 (`-h` / `-v` / `-V`) は既定で終端扱いしない**。`sudo -h host` のように
値を取る別 option と衝突し、終端と誤判定すると**検証が消える**ため、過剰検証側に
倒す。曖昧さの無い `sudo -V` だけ個別に登録した。この結果 `sudo -h gh pr create`
(help のつもりの形) は `-h` の値として `gh` を消費し検証されないが、これは
v0.8.0 と同じ挙動で新たな退行ではない。

**効果は「その wrapper が包む引数列」に限定**する。`watch --help; gh pr create` の
ように別コマンドとして続く形は、セグメント分割が先に走るため従来どおり検証される
(ここを取り違えるとバイパスになる)。

### `timeout` の DURATION は「strtod が受理する形」ではない

`timeout` の DURATION は「浮動小数点数 + 任意の接尾辞」だが、**strtod が受理する =
timeout が受理する、ではない**。coreutils の `timeout.c` は `parse_duration()` で
strtod の上に独自の検証を重ねる:

1. strtod で解釈できること (ERANGE = 桁溢れは許容)
2. `! (0 <= duration)` で弾く → **NaN と負値は拒否**
   (NaN との比較は常に偽なので `0 <= nan` が偽になり拒否される)
3. 数値の後に残ってよい文字は **1 文字だけ**
4. その 1 文字は `apply_suffix()` の switch にある `s` `m` `h` `d` のみ (**小文字のみ**)

| 受理 | 拒否 |
|---|---|
| `30` `1.5` `.5` `5.` `0` `+30` `-0` | `-5` `-1.5` (負値) |
| `1e3` `1E3` `1e-3` `1.5e2` `1E+3` | `1e` `0x` (数値として不完全) |
| `inf` `infinity` `INF` `Infinity` | **`nan` `NaN` `NAN`** (`0 <= nan` が偽) |
| `0x1p3` (16 進浮動小数) | `abc` `5x` |
| `30s` `5m` `2h` `1d` `1.5h` | **`30S` `30M` `30H` `30D`** (大文字接尾辞) |
| | `30ss` (残り 2 文字) |

**この判定は両方向にリスクがある**: 受理しすぎると「実行されないコマンド」で誤 deny、
受理し損ねると wrapper を剥がせず検証が消える。だから strtod の文法ではなく
**timeout の受理規則そのもの**を実装する。

### heredoc の宣言・本文と演算子の共存

heredoc の宣言から本文の終わりまでは、途中に演算子 (`;` `|` `&&` `||`) が来ても
**セグメントを切らない**。切ると本文が後続セグメントに付き、あとで再分割されて
「データとして書いているだけの行」が実行可能な候補になる
(`cat <<EOF; echo done` + 改行 + 本文の形)。

そのうえで `_strip_heredoc_bodies` が**本文と `<<delim` の宣言トークンの両方**を
落とす。宣言を残すと再分割のときに再び「本文待ち」と解釈され、演算子で切れなくなって
**実際に実行されるコマンドが候補から消える**。宣言はもう消費済みなので落として構わない。
here-string (`<<<`) は heredoc ではないので、再スキャン側にも同じ guard を置く。

### 裏が取れず「消費しない」に倒した flag

GNU 専用で開発機の man page に無く、値が**非数値**のもの:
`xargs -a file` / `-d delim` / `--arg-file` / `--delimiter` / `--process-slot-var`。
登録しないと `xargs -a list.txt gh pr close` は候補が不透明のまま残り検証されないが、
これは **v0.8.0 と同じ「検証スキップ」**であって新たな退行ではない。誤って登録して
コマンド名を食う方が危険なので、消費しない側に倒す。

### 数値引数の安全網

flag 表の取り違えに対する**構造的な保険**として、flag 領域を抜けた後に残る
「純粋な数値 (+ 任意の時間単位)」トークンを読み飛ばす (`_ARG_LIKE_RE`)。
実行可能ファイル名が純粋な数値になることは実質無いので、読み飛ばしがコマンドを
食う心配がない。これがあるおかげで:

- 値付き flag の**登録漏れ**があっても、値が数値ならコマンド本体に到達できる
- `watch` のように一次情報を取れない wrapper の flag 表を**空にできる**
  (`watch -q 5 cmd` が bool + 数値なのか値付き flag なのか判らなくても正しく動く)

位置引数を持つ `timeout` だけは自前の DURATION 処理と衝突するため無効にしている。

## 将来 wrapper を追加するときのチェックリスト

`ssh` / `docker run -e` / `kubectl exec` / `xargs` / `timeout` / `stdbuf` /
`setsid` などを透過 wrapper に足したくなったら、**必ず以下を順に実施**する。
途中を飛ばすと `TestWrapperEnvClassificationGuard` が落ちる。

1. **env 挙動を実機で確認**する。`PROBE=x <wrapper> <args> env` (または
   `/usr/bin/env`) に `PROBE` が出るか:
   - 出る → `passthrough`
   - 出ない / 一部のみ → `conditional_scrub` (または非対応)
2. `_WRAPPERS_SINGLE` / `_WRAPPERS_TWO` / `_WRAPPERS_THREE` / `_WRAPPERS_ALIAS` (1 語の別名) /
   `_WRAPPERS_TOOL_ARGS` (`--` までの語を読み飛ばす) / `_BIN_RUNNERS` (CLI 名の前に置く) のどれかに wrapper を
   追加する。`--` の無い形で CLI 名の後ろの option を wrapper が読むなら `_WRAPPERS_TAKE_LATER_OPTIONS` にも、
   CLI 名の後ろの `--` で引数を書き換えて渡す bin runner なら `_BIN_RUNNERS_REWRITE_DOUBLE_DASH` にも足す
   (CLI 名の後ろの option・`--`・引用符で包んだ `'--'` が CLI にどう届くかを実機で確かめる)。service を足した
   ときは `_BIN_RUNNER_NAMES` に CLI 名を足す (`TestBinRunnerNames` が落ちる)。
3. `_WRAPPER_ENV_CLASS` に **同じキーで分類を追加**する
   (`"passthrough"` / `"conditional_scrub"`)。
4. `conditional_scrub` の場合は **scrub 補正ロジックと回帰テストを追加**する
   (`sudo` の `_sudo_preserves_env` + `_normalize_segment` の `collected.clear()`
   が雛形)。`test_only_sudo_is_conditional_scrub` も更新する。
5. wrapper の flag を **3 分類** (値を取らない / 必須引数 / optional 引数) に
   確定させ、根拠を一次情報 (インストール済み man page または `--help` の出力) で
   取って上の監査表に追記する。**記憶や推測で分類しない**。
   - 必須引数 → `_WRAPPER_FLAGS_WITH_VALUE`
   - optional 引数 (`--key[=value]`) → `_WRAPPER_FLAGS_OPTIONAL_VALUE`
     (bare 形は次の token を消費しない。必須側に入れると `xargs --replace gh ...` の
     `gh` を食って検証が消える)
   - 裏が取れない flag は **登録しない** (消費しない側に倒す)。値が数値なら
     `_ARG_LIKE_RE` の安全網が拾う
6. `TestWrapperEnvPropagationContract` の `PASSTHROUGH_CASES` 等に
   **env 伝播/非伝播の固定化ケースを追加**する。
7. 本ドキュメントの表と README の wrapper 節を更新する。

### 特に注意が要る将来 wrapper

| 候補 | env 挙動の罠 | 推奨分類 |
|---|---|---|
| `ssh host cmd` | リモートで実行され **ローカル env は届かない** (`SendEnv`/`AcceptEnv` 次第)。そもそも別ホストなのでローカル CLI 検証の意味が薄い | 透過 wrapper に **足さない** (検証スキップが妥当) |
| `docker run -e FOO ...` | コンテナ内 env はホスト行頭 env と無関係。`-e`/`--env`/`--env-file` を解析しないと誤伝播 | 足すなら専用解析が必須。安易な passthrough は不可 |
| `kubectl exec -- cmd` | Pod 内で実行。ローカル env は届かない | 足さない (検証スキップ) |
| `xargs cmd` | stdin からの引数で cmd を起動。env は継承するが起動回数・引数が動的 | ✅ v0.9.0 で `passthrough` として追加 |
| `timeout 5 cmd` | 透過 (env 継承)。値を取る第1引数 (duration) の消費に注意 | ✅ v0.9.0 で `passthrough` + DURATION 消費として追加 |
| `stdbuf -oL cmd` / `setsid cmd` | 透過 (env 継承) | ✅ v0.9.0 で `passthrough` として追加 |

`ssh` / `docker` / `kubectl exec` のように **「別の実行コンテキストへ移送する」
wrapper は、ローカル行頭 env が届かないので透過 wrapper に足さない**のが原則
(足すと「検証 env ≠ 実行 env」を再生産する)。検証スキップ (allow 相当) に倒すのが
誤 deny 回避ポリシーと整合する。
