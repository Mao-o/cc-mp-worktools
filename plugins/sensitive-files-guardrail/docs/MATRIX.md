# 判定結果マトリクス (MATRIX.md)

全 6 permission_mode (default / plan / acceptEdits / auto / dontAsk /
bypassPermissions) での判定結果を完全列挙する。値は 0.19.0 時点の挙動
(0.13.0 以降の変更は各表の注記にバージョンを付して追記)。設計方針は
[DESIGN.md](./DESIGN.md)、コマンド例の解釈は [README.md](../README.md) を参照。

> 表は紙幅の都合で従来通り 5 列 (default / acceptEdits / auto / dontAsk /
> bypassPermissions) のみ列挙する。**`plan` 列は `auto` 列と同じ判定**
> (`ask_or_allow` の経路 — Bash の静的解析不能ケースと Grep の判定できない
> `glob` (0.34.0) — は allow、機密 path 確定 match は deny、Read/Edit/Grep の
> 判定不能ケースは ask) として読むこと。`acceptEdits` / `dontAsk` のような ask 維持
> 系とは挙動が異なるため、`auto` 列を参照する。

`permission_mode` の既知列挙は `tests/test_envelope_shapes.py` の
`_KNOWN_PERMISSION_MODES` に固定され、`core/output.py::LENIENT_MODES` がその subset で
あることをテストが突合する。CLI 側が新しい mode を追加したときの**必須**更新は
**既知 mode 側** (`_KNOWN_PERMISSION_MODES` / 件数 assert /
`tests/fixtures/envelopes/README.md` の列挙 / 本ファイルと `docs/DESIGN.md` の
mode 記述。完全な一覧は step 5)。**`LENIENT_MODES` への収録は
autonomous 実行モードだと分類が済んだ場合に限る条件付き判断**で、収録すると
`ask_or_allow` が ask から allow に変わる = 判定境界の変更にあたる。分類は
[MAINTAINING.md](./MAINTAINING.md#cli-バージョンアップ時の再実測手順-runbook) の
step 7 (behavioral probe、未実施)、収録判断は step 8。

> 0.13.0 (2026-05-18) で `plan` 列を `auto` と同等の lenient 扱いに戻した。
> 0.6.0 で「現行 CLI では hook 非発火」と判断して dead entry を撤去していたが、
> ユーザー実機で plan mode 中の Bash PreToolUse hook 発火を確認したため再追加
> (詳細は [DESIGN.md](./DESIGN.md) の 2026-05-18 エントリ)。plan mode は副作用
> が plan 承認まで保留されるため、Bash 静的解析不能ケースの `ask_or_allow` は
> autonomous と同じく allow に倒す。機密 path 確定 match (`make_deny`) と
> Read/Edit 用 `ask_or_deny` は plan でも安全側 (deny / ask) を維持する。

## 略号

- **deny**: block。`permissionDecisionReason` を返して LLM に値が露出しない
- **allow**: 素通り (hook は no-op 空オブジェクトを返す)
- **ask**: Claude Code UI でユーザー介在を要求。reason はモデルに届かない
  — ただし**提示先が無い headless (`-p`) では CLI が ask を denial に解決し、
  reason は `tool_result` の error としてモデルに届く** (実測 2026-09-19 / CLI 2.1.276、
  [DESIGN.md](./DESIGN.md) の該当エントリ)。**判定 (下表の各セル) は変わらない**

## Read handler

| ケース | default | acceptEdits | auto | dontAsk | bypassPermissions |
|---|---|---|---|---|---|
| パターン非該当 | allow | allow | allow | allow | allow |
| 機密 + 通常ファイル | **deny** + minimal info (鍵名・型・prefix・status・length) | **deny** | **deny** | **deny** | **deny** |
| `.npmrc` + 認証行なし (0.34.0) | allow | allow | allow | allow | allow |
| `.npmrc` + 認証行あり (0.34.0) | **deny** + minimal info | **deny** | **deny** | **deny** | **deny** |
| `.npmrc` + 読めない / decode 不能 / 64KiB 超 (0.34.0) | **deny** | **deny** | **deny** | **deny** | **deny** |
| `production.env` / `local.env` など `*.env` (0.34.0) | **deny** + minimal info | **deny** | **deny** | **deny** | **deny** |
| 機密 + symlink | ask | ask | ask | ask | **deny** |
| 機密 + 特殊ファイル (FIFO/socket/device) | ask | ask | ask | ask | **deny** |
| 機密 + directory (`.env` がディレクトリの構成、内部バックログ) | ask | ask | ask | ask | **deny** |
| 機密 + 読み取り失敗 (権限/IO) | ask | ask | ask | ask | **deny** |
| redaction engine 内部例外 | ask | ask | ask | ask | **deny** |
| patterns.txt 読込失敗 | ask + stderr | ask | ask | ask | **deny** + stderr |
| 32KB 超 | keyonly deny | keyonly | keyonly | keyonly | keyonly |

> **0.34.0 で判定境界が変化 (2 件)**。
>
> 1. **`.npmrc` の内容ゲート (deny → 条件つき allow)**。`.npmrc` は pnpm /
>    yarn を使う repo でほぼ必ず commit される設定ファイル (`engine-strict` /
>    `auto-install-peers` / `@scope:registry`) で、トークンを含むのは一部。
>    既定 patterns からは**外さず**、Read が既に開いているファイルの**中身**で
>    確定する: 認証らしい行が 1 行も無ければ allow、あれば従来どおり deny。
>    「認証らしい行」= 行頭空白と `#` / `;` コメントを除いたうえで、
>    **キー部** (最初の `=` の左) が
>    (a) `//` で始まる、
>    (b) `key` `cert` `keyfile` `certfile` `cafile` `otp` `_auth` `_authToken`
>    `_password` `username` `email` `always-auth` に**完全一致**する、
>    (c) `_auth` `_password` `username` `email` `always-auth` `keyfile`
>    `certfile` `cafile` を**含む**、
>    または **値部**が (d) `scheme://user[:pass]@host` 形 (URL に埋め込んだ credential。パスワード区切り `:` が無い `TOKEN@host` も npm は Basic 認証に載せるので含める。
>    credential。`registry=` / `@scope:registry=` / `proxy=` / `https-proxy=`
>    などキー名を問わない) のいずれか。大文字小文字を区別せず、キー名の
>    `-` と `_` の差は吸収する。**値の有無は問わない**
>    (`${NPM_TOKEN}` のような環境変数参照も deny 側)。判定できない
>    事情 (読めない / UTF-8 として decode できない / 64KiB 超) はすべて deny
>    (fail-closed)。deny したときは reason の**先頭 1 行**に
>    「認証設定行 N 件 (キー名: …)」を出す (値は出さない) — 既存の minimal
>    info は ini の keys-only scan なので `//registry…/:_authToken` を拾わず、
>    無害な設定キーだけが並んで「なぜ block したか」が読めなかったため。
>    テスト: `tests/test_npmrc_gate.py`
>    (`TestReadHandlerNpmrcGate` / `TestAuthLineDetection` /
>    `TestNpmrcDenyReasonShowsTheEvidence`)。
>    (c) と (b)(d) は**併存**する: (b) の完全一致だけに整理すると
>    `foo_auth=` のような非標準キーが deny → allow に落ちるため
>    (`test_substring_only_key_is_still_auth` が床)。
>    **Bash / Edit / Write 表は不変** — `cat .npmrc` は従来どおり deny
>    (operand ごとにファイルを開くのは設計変更にあたるため)。`.pypirc` /
>    `.netrc` も従来どおり内容に依らず deny。
> 2. **`*.env` を既定 patterns に追加 (allow → deny)**。`*.envrc` があるのに
>    `*.env` が無いという非対称で、`production.env` / `local.env` が allow
>    だった (`redaction/engine._detect_format` は `foo.env` を dotenv として
>    扱っており実装とも食い違っていた)。除外 (`!*.example` 等) は従来どおり
>    後勝ちなので `foo.env.example` は allow。テスト:
>    `tests/test_e2e.py::TestE2EReadHandler::test_read_suffix_dotenv_deny` /
>    `test_read_suffix_dotenv_template_still_allowed`、
>    `tests/test_matcher.py::TestMatcherDotenv::test_suffix_dotenv_basename`。
>    Bash 側の影響は下の Bash 表の注記を参照。
>
> 0.9.0 で dotenv の minimal info を拡張: 値クラス (14 種、`url` / `email` /
> `uuid` / `aws_access_key` / `stripe_secret` / `stripe_pk` / `github_pat` /
> `openai_key` を追加)、識別子型 prefix (`sk_live_` / `AKIA` / `ghp_` 等)、
> value status (`<set>` / `<empty>` / `<placeholder>` / `<short>` / `<long>` /
> `<looks_truncated>`)、生の文字数 (`length=N`)、placeholder 一致ラベル
> (`matched="..."`) を追加。実値そのものは引き続き出さない。詳細は
> [DESIGN.md](./DESIGN.md#dotenv-minimal-info-の拡張-090-e1--e2)。
>
> **0.14.0 (E5)** で上記 status (`<set>` / `<empty>` / `<placeholder>` /
> `<long>` / `<looks_truncated>` + `length=N` + `matched="..."`) を
> **JSON / TOML の str scalar 値**、および **YAML の top-level 抽出** にも
> 横展開した。`<short>` は型クラス前提のため dotenv 限定、`prefix=...` は
> 識別子型限定。bool / num / null / array / object には status を出さない。
> yaml は完全パースしないため status 系は出さず top-level key 名と nested
> 件数のみ。下表 (機密 + 通常ファイル deny) の reason に乗る情報量だけが
> 拡張され、deny / allow / ask の判定境界は変化なし。詳細は
> [DESIGN.md](./DESIGN.md#jsontomlyaml-の-status-拡張-0140-e5)。
>
> 0.10.0 で **Bash deny の reason** にも上記 minimal info を埋め込むようになった
> (Read 同等)。`first_token` カテゴリ別 (`read_full` / `read_partial` / `search`
> / `mutate` / `load` / `move` / `history` / `transfer` / `archive`) で意図に
> 応じた suggestion (direnv / 1Password CLI / `git rm --cached` / `--exclude=`
> 等) を返し、grep family では env-var 名抽出 + dotenv 照合で
> `matched_pattern_keys: [...]` を出す。**deny 動作の判定境界は変化なし**で、
> 下表の deny / allow / ask は 0.9.0 と完全に同じ。詳細は
> [DESIGN.md](./DESIGN.md#bash-deny-の-category-別-reason-0100-e3--e4)。
>
> **0.17.0 で判定境界が変化** (直近では 0.14.0 の metadata-only allow、0.14.1 の
> `git ls-files --format` hard-stop 形 deny → ask_or_allow 降格に続く変更): `awk` / `sed` を
> `_OPAQUE_WRAPPERS` から外し operand scan に到達させた。opaque の基準は
> 「operand が静的に file path と判らない」ことで、script 引数の後ろが素直に
> file operand である awk / sed は当てはまらないため。
> `sed -n 1,5p .env` / `sed -i s/x/y/ .env` / `awk /re/ .env` / `awk -f s.awk .env`
> は **全 mode で deny 固定** になり、非機密 operand の `sed -n p notes.txt` は
> ask → **allow** に緩む。`sed ... > out` 等の副作用形は
> `_SAFE_READ_FIRST_TOKENS` 外のまま ask 維持。`awk '{...}'` は hard-stop が
> 先に発火するため 0.17.0 時点では対象外だった。
>
> **0.18.0 で判定境界が変化**: `_has_hard_stop` を **quote-aware** にし、
> シングルクォート内の hard-stop char (`$` `` ` `` `(` `)` `{` `}` `<`) を
> 無視する。Bash はシングルクォート内を展開しないため静的解析を妨げない。
> これで 0.17.0 の残り穴だった `awk '{print}' .env` / `sed 's/(=)/X/' .env` が
> operand scan に到達し **全 mode で deny** になる。`git ls-files
> --format='%(objectname)' .env` も本来の `_GIT_LS_FILES_OBJECT_OPTS` 経路
> (`-s` / `--stage` と同じ deny) に到達する。緩めない側: ダブルクォート内
> (`echo "$(cat .env)"` は展開されるため ask 維持)、クォート外のバックスラッシュ
> エスケープ (`\'` はクォートを開かない)、`\r` (端末表示偽装 guard なので
> クォート内でも hard-stop)。副次効果として非機密 operand の
> `grep '(=)' notes.txt` / `awk '{print $1}' notes.txt` は ask → **allow** に緩む。
>
> 同じクォート外エスケープ規則を `_split_command_on_operators` にも適用する
> (両 scanner の字句状態同期)。`echo \' ; cat .env ; echo '{'` は 3 segment に
> 割れて `cat .env` が **全 mode で deny** (同期前は 1 segment に潰れ allow)。
> `\<newline>` は行継続として結合するため `cat \<newline>.env` も deny。
> Bash コメント (クォート外・単語先頭の `#` 〜 行末) も両 scanner が認識する:
> `echo ok # ' {` ⏎ `cat .env` ⏎ `echo ok # '` は 3 segment に割れて `cat .env`
> が **全 mode で deny** (認識前はコメント内の `'` で 1 segment に潰れ default
> でも allow)。コメント内の `{` `$(` は ask に倒さない (`echo hi # {x}` は
> allow、`cat .env # {` は deny)。行継続 `\<newline>` は単語状態を変えないので
> `echo safe\` ⏎ `#joined; cat .env` の `#joined` はコメントではなく
> `cat .env` が **全 mode で deny**。継続をまたいで合成される演算子
> (`ls &\` ⏎ `& cat .env` = `ls && cat .env`) も正しく区切る (両 scanner が
> 1 つの lexer を共有)。コメント末尾の `\` は行継続にならず次行は実行される。
> 単独の `&` (非同期リスト、`ls '{' & cat .env`) も区切る (`2>&1` / `&>` の
> `&` は除く)。
>
> awk / sed のプログラム文字列内の動的構文 (awk: `system(` `getline` `|` `>`
> `@include` `@load` `-f` / sed: `e` `r` `R` `w` `W` `-f`) は operand scan の **後** で
> `ask_or_allow` に戻す (`awk 'BEGIN { system("cat .env") }'` は default で
> ask、autonomous で allow = 0.17.0 と同じ)。機密 operand 付き
> (`awk 'BEGIN{system("x")}' .env`) は deny が優先。sed は走査 parser で
> コマンド位置を求めるため、密着引数 (`r.env` / `2r/etc/hostname`) や `-e`
> 密着の `s///e` も ask、置換文字列・正規表現・ラベル内の `e` `r` `w`
> (`s/foo/replacement/` / `/^e/p` / `:retry`) は allow のまま。オプション引数
> (`sed -l 80 'e …'`) は値を読み飛ばしてスクリプトを検査する。
>
> シングルクォート内 hard-stop char の緩和は first token が inert allow-list
> (`_QUOTE_RELAX_FIRST_TOKENS`: safe-read (pager 系除く) / metadata-only / awk /
> sed / `git` `find` `sort` `cut` `tr` `jq` `curl` `cp` `rm` …) にあるときだけ。
> allow-list 外 (`docker run img 'cat ${X:-.env}'` / `make 'X=$(…)'` / `less
> '+!…' f` / 未知のコマンド) と、inert でも別インタプリタへ委譲する形 (`find .
> -exec sh -c '…' ';'` / first token 以外の `bash` `python3` `xargs` `awk` `sed`
> / git の `-c` `--config-env` 付き `git -c core.pager='…' log`) は default で
> ask、autonomous で allow (0.17.0 と同じ)。`git -c alias.x='!cat .env' x` は
> クォート内 hard-stop が無くても ask。委譲先の無い `grep -E 'a(b)' f` / `find .
> -name '{x}'` / `jq '{a: .b}' f` / `git log --format='%(trailers)'` は allow。
> `curl` は URL の `{a,b}` を自分で glob 展開するので inert ではなく
> (`curl -s 'file:///…/.en{v,x}'` は ask)、git は `_GIT_INERT_SUBCOMMANDS` 外
> (`rebase --exec` / `bisect run` / `submodule foreach` / 未知 = alias) で ask、
> sed の省略 long option (`--expr='e …'`) も解決してスクリプトを検査する。

> **0.22.0 で判定境界が変化** (operand の取り出し方の修正、5 件): (1) grep 系 /
> jq / awk / sed の **第 1 positional は pattern / filter / script** で path では
> ない — `grep .env README.md` / `rg -n id_rsa .` / `jq '.env' package.json` /
> `sed -n 's/.env/X/p' README.md` は deny → **allow** (pattern を option で与える
> `grep -e PAT file` / `grep -f FILE file` では positional は全て path)。
> (2) **値が path ではない option の値** を path として読まない — `git log -S.env` /
> `--grep=.env` / `--author=` / `--format=` / `grep --exclude='.env'` /
> `--exclude-dir=` / `--include='*.env'` / `rg -g` / `tar --exclude` /
> `rsync --exclude` / `zip -x` / `jq --arg` / `diff -I` は deny → **allow**
> (`handlers/bash/command_specs.py` に登録したコマンド・option のみ。値が path の
> `-f FILE` / `--files-from` / `--slurpfile` / `--output` は deny 維持)。(3) glob の
> dotenv 判定を **shell の意味論** に — 裸の `*` / `?env` / `[.]env` / `*.envrc` は
> dotfile に展開されないので deny → **ask / allow**、`*/.env` は `sub/.env` に
> 展開されるので ask / allow → **deny**。(4) Bash operand の機密判定は
> **basename のみ** (parts 一致を使わない。0.24.0 からは root 相対の path 形 rule
> も評価するが、親 dir 名は引き続き見ない) — `cat .env/bin/activate` は deny →
> **allow**。(5) **heredoc 本文を segment 分割から外す** — `cat > x.py <<'PY'` の
> 本文 `n = kb * 1024` が deny を起こさない (演算子行は `<` で従来どおり ask /
> allow)。改善側で deny になるのは `grep foo README.md >.env` (密着 redirect の
> 書込み先) と `cat */.env` / `cat **/.env` の 3 形。Codex R1 で保守側に戻した
> 形: 同一コマンド内で `shopt -s dotglob` / `GLOBIGNORE=` / `setopt globdots` を
> 有効化しているときの glob (`shopt -s dotglob; cat *` は deny)、算術式
> `$((1<<2))` / `$[1<<2]` の `<<` (heredoc 検出から除外)、tar
> `--exclude-ignore=FILE` (FILE の中身を読むので path)、gawk `-i FILE` /
> `--include=FILE` と ack `--ackrc FILE` (pattern 枠を持つコマンドで値を読む
> option は path 登録が必要。`gawk -i .env 'BEGIN {…}'` は deny)。
> 算術追跡の**既知の限界** (0.33.2 で明文化): 配列添字 `a[1<<2]=x` /
> `${a[1<<2]}` と部分文字列 `${x:1<<2:2}` の `<<` は追跡せず heredoc 扱いのまま。
> 偶然の delimiter に完全一致する行が後続にあるときだけ間の行が消える
> (無ければ fallback の行分割で deny)。裸の `[` は日常的に現れるため意図的に
> 追跡しない。

> **0.25.0 で判定境界が変化** (判定境界バッチ、2026-08 精査。4 件 + 隔離内
> レビューで発覚した clobber 形の取りこぼし 1 件):
> (1) **hard-stop segment のリテラル operand 救済 scan** — 単純変数展開
> (`$NAME` / `${NAME}`) を「不明な 1 文字列」placeholder に置換して hard-stop が
> 消える segment は通常の operand scan を再実行し、**deny だけを採用** する。
> `cat $PWD/.env` / `cat "$PWD/.env"` / `grep KEY $CFG/.env` / `cat $OPTS .env` /
> `cat $HOME/keys/server.pem` は ask / allow → **deny** (変数の展開結果に依らず
> basename が確定する形のみ。`cat $X` / `cat $(pwd)/.env` /
> `${X:-…}` / `$PAGER .env` は従来どおり ask / allow。`cat $X.env` は 0.25.0
> 当時は ask / allow 側だったが、**0.34.0 の `*.env` 追加で deny に移った** —
> `$X` が何に展開されても末尾が `.env` なので basename が suffix rule に
> 一致する)。(2) **residual metachar の
> quote-aware 化** — クォート内・エスケープ済みの `|` `&` `>` `<` は演算子に
> なれないので ask に倒さない。`git commit -m 'fix: a & b'` / `echo 'a|b'` /
> `jq '.a | .b' cfg.json` は ask → **allow**、`mv 'a|b' .env` は機密 operand が
> 見えるようになり ask / allow → **deny**、`ls '>.env'` / `ls \>.env` は
> クォート済み operand を fused redirect と誤認していた deny → **allow**
> (無クォートの `ls >.env` / `echo KEY=val > .env` は従来どおり)。
> (3) **ダブルクォート内の不活性 char (`(` `)` `{` `}` `<`) を hard-stop に
> しない** (`$` バッククォートは展開が生きるので維持) — `git ls-files
> --format="%(objectname)" .env` が単一クォート形と同じ **deny** に揃い
> (verdict がクォートの書き方だけで分かれる非一貫性の解消。無クォート形は実
> bash で syntax error になる形なので hard-stop の ask / allow のまま)、
> `git diff "HEAD@{1}"` / `git stash apply "stash@{0}"` / `awk "{print}" f` は
> ask → **allow** (0.18.0 のシングルクォート緩和と同じ inert gate / 委譲判定 /
> awk・sed 動的構文判定が二重クォートにも適用される)。(4) **sed のオプション
> 経由 script は positional 枠を消費** — `-e` / `--expression` / `-f` があれば
> positional は全て入力ファイル (sed の仕様)。`sed -e 's/a/b/' report.txt` の
> `report.txt` を script として再解析し先頭文字で `sed_dynamic:r` の ask に
> 倒していた誤検知が **allow** になる。(5) **`>\|` clobber 上書きを `>` と
> 同じ書込みリダイレクトとして分割** — splitter が `>` 演算子を bash と同じ
> 最長一致で読む (`>>` / `>\|` は 2 文字で 1 演算子)。0.24.0 までは `>\|` の
> `\|` を pipe として区切り、target が「機密パスだけの segment」に割れて
> 書込み判定に届かず、機密パスへの clobber 上書き (noclobber を明示的に無視
> する破壊的 truncate) が first_token を問わず**全 mode allow** で素通り
> していた。spaced / fused / fd 番号付き (`2>\|` / `12>\|`) の全形が `>` 形と
> 同じ deny / ask / allow に揃う (下の redirect 各表)。
>
> 救済 scan (1) には **全読み一致ゲート** がある: 変数の展開結果によって機密
> operand の**役割**が変わる形があるため、deny を採用するのは次の 3 つの読み
> すべてで「機密ファイル operand」に分類されるときだけにし、食い違えば従来
> どおり ask / allow に倒す。
>
> - **読み 1 (展開が 1 語になる)**
> - **読み 2 (展開が語ごと消える)** — 非クォートの変数展開は空文字列になると
>   語ごと消える (bash の word splitting)。`grep $PAT .env` は `PAT` が空なら
>   `grep .env` になり、`.env` は FILE ではなく**検索 pattern** として解釈
>   される (入力は stdin) ため、ファイルは読まれない。`grep $PAT .env` /
>   `sed $SCRIPT .env` / `awk $PROG .env` / `jq $F .env` / `rg $PAT .env` /
>   `git log -n $N .env` は ask / allow
> - **読み 3 (展開がオプショントークンになる)** — 語全体が展開である語 (bare
>   expansion word) は `-e` のような**値を取るオプション**にも展開されうる。
>   `X=-e` のとき `grep -e KEY $X .env` は `grep -e KEY -e .env` として実行
>   され、`.env` は第 2 の検索 pattern になる。**クォートは word splitting を
>   止めるだけでオプション解釈は止めない**ので、読み 2 と違いクォート形も対象:
>   `grep "$PAT" .env` / `sed "$SCRIPT" .env` / `awk "$PROG" .env` /
>   `jq "$F" .env` / `rg "$PAT" .env` / `grep -e KEY $X .env` /
>   `git log $OPT .env` / `tar -cf out.tar $X .env` は ask / allow。
>   読みは **arity (consume する語数) ごと**に作るので、`jq . $X NAME .env`
>   (`X=--arg` なら `NAME` と `.env` の 2 語を値として飲む) や
>   `grep "$PAT" other .env` (`PAT=--include` なら `other` を飲んで `.env` が
>   検索 pattern になる) も ask / allow
>
> deny 維持: 語**内**に展開がある形 (`cat $PWD/.env` / `grep -e KEY $D/.env`)、
> 値を取るオプションを持たないコマンド (`cat $OPTS .env` / `head $OPTS .env`)、
> 値が path のオプションしか噛まない形 (`grep -f $F .env`)、bare expansion word
> が機密 operand より後ろにある形 (`grep -e KEY .env $X`)、機密 operand との
> 距離が spec の宣言 arity を超える形 (`jq . "$X" NAME other .env` /
> `git log "$OPT" other .env`)。
> 第 1 positional の意味 (pattern / program / path)
> と option の値の消費は operand scan の既存 spec が知っているので、
> コマンドを列挙し直さずに 3 つの読みを評価する (読み 3 の反例も spec が
> 宣言する arity ごとに代表を 1 つ借りるだけで、コマンドを列挙し直さない)。
>
> 安全リダイレクト (`2>/dev/null` / `2>&1` 等) の判定は **演算子の live 性と
> target の quote removal を分離** する。bash は target をクォート除去してから
> 使うので `2>"/dev/null"` / `2>'/dev/null'` / `2>&"1"` / `2> "/dev/null"` は
> 無クォート形と同じ安全リダイレクト。演算子部までクォート内の形
> (`echo '2>/dev/null'`) は従来どおりデータとして扱う。
>
> 旧版 (main) との同一コーパス diff (1,344 コマンド × default / auto =
> 2,688 verdict): 変更 246 件 = deny 増 178 / deny 減 8 / ask → allow 60、
> **説明不能ゼロ** (全件が上記 (1)〜(5) に分類)。
>
> **0.31.0: minimal info の中身のみ変化 (判定境界は 1 セルも不変)**。
> (a) 32KB 以下の inline 経路で BOM / UTF-16 を判定してからデコードする
> (`redaction/decoding.py`) — BOM 付き `.env` で先頭 1 鍵が消える / UTF-16 `.env`
> が `entries: 0` = 「空」と報告される誤情報の修正。(b) placeholder 判定を厳格化
> し、`test_51H8xKq…` / `dev_a8f3c2e1b9d7` のような**実トークン**を
> `<placeholder>` と誤標識しなくなった (`<set>` に戻る)。(c) `entries: 0` かつ
> 中身があるときは「エンコーディングか format が違うかもしれない」旨を添える。
> いずれも deny / allow / ask は変わらない。詳細は
> [DESIGN.md](./DESIGN.md#入力エンコーディングの推定-0310)。

## Bash handler — 機密確定 match (全 mode で deny)

以下は全 mode で **deny 固定** (autonomous を含む)。

| コマンド |
|---|
| `cat .env`, `less .env`, `head .env`, `source .env` |
| `head -n 1 .env`, `cat -- .env`, `tail -f .env` |
| `cat .env && pwd`, `false \|\| cat .env`, `cat .env; pwd`, `cat .env \| head` |
| `cat .env \| sed 's/(=)/X/'`, `cat .env \| grep '(=)'` (0.11.0: 後段 segment の hard-stop は seg 単位再評価のため seg1 の literal match で deny 短絡) |
| `head .env \|\| cat $X \|\| echo done`, `cat $X \| head .env \| wc -l` (0.11.0: hard-stop segment を含んでも他 segment で literal match があれば deny に到達) |
| `cat .env 2>/dev/null` (安全リダイレクト剥離後に機密 path) |
| `grep SECRET .env`, `base64 .env`, `xxd .env` |
| `sed -n 1,5p .env`, `sed 's/f/b/' .env`, `sed -i 's/f/b/' .env`, `awk /re/ .env`, `awk -f s.awk .env` (0.17.0: awk / sed を `_OPAQUE_WRAPPERS` から除外) |
| `awk '{print}' .env`, `awk '{print $1}' .env`, `sed 's/(=)/X/' .env` (0.18.0: hard-stop が quote-aware になりシングルクォート内 `{` `}` `$` `(` `)` を無視。0.17.0 の残り穴が閉じた) |
| `timeout 1 cat .env`, `nice cat .env`, `stdbuf -o0 cat .env`, `busybox cat .env` |
| `cp .env /tmp/x`, `mv .env .env.old` |
| `curl file://.env`, `git show HEAD:.env` |
| `grep --file=.env foo`, `grep -f.env foo`, `grep -f .env foo`, `grep TODO .env`, `rg -f pats.txt .env`, `jq . .env` (値が path の option / pattern の後ろの file operand) |
| `git log -p .env`, `git log -L1,10:.env`, `git log --pretty .env -p`, `git log --output=.env`, `git commit -F .env`, `tar -T .env -cf out.tgz`, `rsync --files-from=.env src dst`, `jq --slurpfile x .env . cfg.json` (0.22.0: 値が path の option は候補に残す。`--pretty` は値省略可なので分離形の次 token は path) |
| `cat prod.env`, `head -n 5 local.env`, `cat sub/production.env`, `mv old.env new.env`, `curl -o out.env https://…`, `tar -cf out.tar app.env`, `cat $X.env`, `cat $A/$B.env` (0.34.0: `*.env` を既定 patterns に追加。`$X.env` は展開結果に依らず末尾が `.env`) |
| `ssh host 'cat app.env'`, `docker run img 'cat x.env'`, `kubectl exec pod -- cat app.env`, `git -c alias.x='!cat .env' x` (0.34.0 の **過剰 deny 側の副作用**。spec を持たないコマンドに渡された引数 (クォート済み / 裸を問わない) が suffix `*.env` に一致する。いずれも実際に dotenv を読む形なので保護を落とす方向ではない) |
| `cat .env*`, `cat .envrc*` (operand glob が shell の展開で `.env` / `.envrc` に一致) |
| `cat .e[n]v`, `cat .en?` (`.env` literal 一致 char class / `?`。先頭は literal `.`) |
| `cat */.env`, `cat **/.env` (0.22.0: path 要素ごとの展開で basename 側が `.env`。0.21.x までは ask / allow) |
| `grep foo README.md >.env` (0.22.0: 密着形 redirect の書込み先。分離形 `> .env` は従来から deny) |
| `shopt -s dotglob; cat *`, `GLOBIGNORE=x; cat *`, `setopt globdots; cat *` (0.22.0: 同一コマンド内で dotglob 系を有効化すると `*` は dotfile にも展開されるので fnmatch の意味論に戻す) |
| `cat $PWD/.env`, `cat ${PWD}/.env`, `cat "$PWD/.env"`, `REPO=. ; cat $REPO/.env`, `grep KEY $CFG/.env`, `head -n 3 ${DIR}/.env`, `cat $HOME/keys/server.pem`, `cat $X/id_rsa`, `cp $SRC/.env /tmp/x`, `cat $D/.env*`, `shopt -s dotglob; cat $D/*` (0.25.0: 単純変数展開を placeholder に置換した救済 scan。展開結果に依らず basename が機密 pattern に一致する形だけ deny) |
| `cat $OPTS .env`, `cat "$OPTS" .env`, `cat $X .env`, `head $OPTS .env`, `head -n $N .env`, `grep -f $F .env`, `grep -e KEY .env $X`, `tar -cf out.tar .env $X`, `git log $OPT -- .env`, `zip $OPT out.zip .env`, `jq . "$X" NAME other .env`, `git log "$OPT" other .env` (0.25.0: 変数と同居していても literal operand は救済 scan が拾う。**3 つの読みすべてで機密ファイル operand になる形に限る** — 下の ask / allow 表を参照。`git log $OPT -- .env` は `$OPT` が値を取るオプションに展開されると `--` の方が値として消費されるので `.env` は pathspec のまま。最後の 2 例は機密 operand との距離が spec の宣言 arity を超えるため、どのオプションに化けても飲み込めない) |

> **spec 被覆に依存する境界 (0.25.0 の開示)**: 語が消える読み (読み 2) と
> オプショントークンの読み (読み 3) の解釈はどちらも `command_specs` に依存
> する。`head -n $N .env` は deny、`git log -n $N .env` は ask — 違いは `-n` が
> 値を取る option として登録されているかだけで、実 bash では
> `head -n .env` も (invalid number で) ファイルを開かない。spec 未登録の
> コマンドは 0 語読みでも positional 扱いになり、literal 形 (`head -n .env` は
> 0.24.0 以前から deny) と同じ結論に落ちる = **未登録側は保守的に倒れる**。
> 読み 3 も同じで、spec の無いコマンド (`cat $OPTS .env` / `head $OPTS .env`)
> では「値を取る option」を知らないため arity 0 (値を取らない flag) の読みしか
> 作られず deny 維持になる (`cat` は実際に値を取る option を持たないので正しい
> 結論だが、spec 未登録で実際には持つコマンドでは過剰 deny = 摩擦側に倒れる)。
> spec が宣言していない arity も同じ (`jq` の宣言 arity は最大 2 なので
> `jq . "$X" NAME other .env` は deny 維持)。
> 後から `head` の spec を足すとこの verdict は ask に変わる (spec の被覆は
> 「deny を外す側」なので漏れ = 現状維持という 0.22.0 の原則どおり)。
| `awk "{print}" .env`, `sed "s/(=)/X/" .env`, `git ls-files --format="%(objectname)" .env` (0.25.0: ダブルクォート内の `{` `(` は不活性。単一クォート形と同じ deny 経路に到達) |
| `mv 'a|b' .env` (0.25.0: クォート内 `\|` は演算子ではないので residual ask にならず、literal 機密 operand の deny に到達) |

> 0.8.0 で **prefix normalize** (`FOO=1 cat .env` を `cat .env` と解釈する処理) と
> **既定 rules 候補列挙** (`cat *.key` / `cat id_rsa*` / `cat cred*.json` を
> 既定 rules 交差で deny する処理) を撤廃した。これらは思想 1 (うっかり露出予防、
> 敵対的防御は非目的) に整合しないため。撤廃された経路に該当するコマンドは
> 「Bash handler — 静的解析不能」表へ移動。

## Bash handler — 非機密 operand (全 mode で allow)

| コマンド |
|---|
| `echo foo`, `ls -la`, `npm test`, `date`, `pwd`, `make build` |
| `cat README.md`, `grep foo README.md`, `cat README.md 2>/dev/null` |
| `ls \| head`, `git status && git log 2>/dev/null \|\| true` |
| `cat .env.example`, `cat .env.sample` (literal、テンプレ除外 last-match-wins) |
| `sed -n p notes.txt`, `awk /x/ notes.txt` (0.17.0: opaque 除外の副次効果で ask → allow。false positive 減) |
| `grep '(=)' notes.txt`, `awk '{print $1}' notes.txt`, `echo '$(cat .env)'` (0.18.0: hard-stop quote-aware 化の副次効果で ask → allow。シングルクォート内は展開されない) |
| `grep .env README.md`, `grep -rn '.env' src/`, `grep -v '.env' out.txt`, `rg -n id_rsa .`, `ag '.env' .`, `jq '.env' package.json`, `git grep -n '.env' -- src/`, `grep -e .env README.md` (0.22.0: 第 1 positional は pattern、`-e` の値は pattern) |
| `git log -S.env --oneline`, `git log --grep=.env`, `git log --grep -x.env`, `git log --author=.env`, `git log --format=.env`, `grep -rn TODO --exclude='.env'`, `grep -rn TODO --exclude-dir=.env`, `grep -rn TODO --include='*.env'`, `rg TODO -g '*.env'`, `tar --exclude='.env' -czf out.tgz src`, `rsync -a --exclude='.env' src/ dst/`, `zip -r out.zip src -x '.env'`, `jq --arg k .env '.[$k]' cfg.json`, `diff -I .env a b` (0.22.0: 値が path ではない option の値) |
| `sed -n 's/.env/X/p' notes.txt`, `awk '/.env/ {print}' notes.txt`, `cat .env/bin/activate`, `source .env/bin/activate` (0.22.0: script は path ではない / Bash operand は親 dir 名を見ない。0.24.0 の path 形 rule は root 相対で評価するが既定 patterns には無い) |
| `cat *`, `git add *`, `cp * /tmp/dest/`, `cat ?env`, `cat [.]env`, `cat *.envrc`, `cat *.env` → **ask / allow** (0.22.0: shell の `*` / `?` / bracket 式は dotfile に展開されない。deny から他の不確定 glob と同じ ask_or_allow へ。**`cat *.env` は 0.34.0 で `*.env` を既定 patterns に足した後も ask / allow のまま** — glob 判定は既定 rules への候補列挙ではなく dotenv literal stem (`.env` / `.envrc`) への展開可能性だけを見る 0.8.0 の縮約で、`*.env` は先頭ドットの `.env` には展開されず、`prod.env` に展開されうることは patterns を見ないと分からない。候補列挙の復活は 0.8.0 で意図的に撤去した設計判断なので 0.34.0 では戻さない。テスト: `tests/test_bash_handler.py::TestSuffixDotenvOperand` の `ASK_OR_ALLOW_CASES` の行 `test_star_dot_env_glob_stays_lenient`) |
| `cat > x.py <<'PY'` + 本文 `n = kb * 1024` + `PY` → **ask / allow** (0.22.0: heredoc 本文は segment にしない。演算子行は `<` で hard-stop) |
| `git commit -m 'fix: a & b'`, `git commit -m 'a & b' 2>&1`, `echo 'a\|b'`, `echo "a > b"`, `tar -cf out.tar 'weird\|name'`, `jq '.a \| .b' cfg.json`, `git log --grep='a&b' --oneline`, `echo \> x` (0.25.0: クォート内・エスケープ済みの metachar は literal データ。residual ask に倒さない) |
| `git diff "HEAD@{1}"`, `git stash apply "stash@{0}"`, `awk "{print}" notes.txt`, `sed "s/(=)/X/" notes.txt`, `echo "{a,b}"`, `echo "a<b"`, `cat "file(1).txt"`, `git commit -m "fix (parser) & cleanup"` (0.25.0: ダブルクォート内の `(` `)` `{` `}` `<` は不活性。0.18.0 のシングルクォート形と同じ扱い) |
| `sed -e 's/a/b/' report.txt`, `sed -e p e.txt`, `sed --expression=p e.txt`, `sed -ne p e.txt`, `sed -e p -- e.txt` (0.25.0: `-e` / `--expression` / `-f` があれば positional は全て入力ファイル。script として再解析しない) |
| `grep $PAT .env`, `sed $SCRIPT .env`, `awk $PROG .env`, `jq $F .env`, `rg $PAT .env`, `ag $PAT .env`, `git grep $PAT .env`, `grep $PAT .env README.md`, `git log -n $N .env` (0.25.0 読み 2: 非クォートの変数展開が空になると語ごと消え、`.env` が pattern / program / option 値の枠に落ちてファイルとして読まれない。1 語読みと 0 語読みが食い違うので救済 scan の deny を採用しない) |
| `grep "$PAT" .env`, `sed "$SCRIPT" .env`, `awk "$PROG" .env`, `jq "$F" .env`, `rg "$PAT" .env`, `grep -e KEY $X .env`, `grep -e KEY "$X" .env`, `git log $OPT .env`, `git diff $OPT .env`, `diff $OPT .env other.txt`, `tar -cf out.tar $X .env`, `rsync $OPT .env /tmp/x`, `ag $OPT .env`, `ack --match KEY $X .env`, `git grep -e KEY $X .env` (0.25.0 読み 3: 語全体が展開である語は値を取るオプションにも展開されうる。`X=-e` なら `grep -e KEY $X .env` は `grep -e KEY -e .env` として実行され `.env` は第 2 の検索 pattern。**クォートしてもオプションとしては解釈される**ので読み 2 と違いクォート形も対象) |
| `jq . $X NAME .env`, `jq . "$X" NAME .env`, `jq "$X" NAME .env`, `jq . "$X" NAME $HOME/.env` (0.25.0 読み 3 / arity 2: `X=--arg` なら `NAME` と `.env` がオプションの 2 値として消費され、jq は stdin から読む) |
| `git $OPT log .env`, `git "$OPT" log .env`, `git $OPT show HEAD:.env`, `git $OPT log -- .env`, `git $A $B log .env`, `git $SUB log .env` (0.25.0 読み 3 / `git` の global option 区間: `OPT=-C` なら `log` が値として消費され `.env` がサブコマンド位置に落ちる = ファイルは開かれない。git は option 表を 2 つ持つので arity 代表も両方から借りる) |
| `grep "$PAT" other .env`, `grep $PAT other .env`, `rg "$PAT" other .env`, `sed "$SCRIPT" other .env`, `awk "$PROG" other .env`, `ack "$PAT" other .env`, `git grep "$PAT" other .env` (0.25.0 読み 3 / pattern 枠を閉じないオプション: `PAT=--include` なら `other` が値として消費され `.env` が検索 pattern になる) |
| `jq . $A $B NAME .env`, `grep -e K $A $B $C $D .env` (0.25.0: 読みの総数 = 語数 × (arity 種類数 - 1) + 1 が上限 4 を超える病的な形は評価せず救済 scan を諦める = 摩擦側。`hard_stop_literal_option_budget`) |
| `git commit -m x 2>"/dev/null"`, `make build 2>'/dev/null'`, `make build 2> "/dev/null"`, `make build 2>&"1"`, `make build 2>"&1"`, `make build &>"/dev/null"` (0.25.0: bash は target をクォート除去してから使うので無クォート形と同じ安全リダイレクト。演算子の live 性だけを剥離条件にする) |

## Bash handler — read-only first_token allow-list (0.12.0 新設, 全 mode で allow)

`first_token` が `_SAFE_READ_FIRST_TOKENS` (`ls cat head tail nl tac bat less
more view wc file stat du df tree grep egrep fgrep rg ag ack od xxd hexdump`)
に該当する segment は、residual metachar (0.25.0 から `_live_operator_metachars`
の quote-aware 判定) の ask 経路を **スキップして operand scan に直行** する。
`>`/`>>` 出力リダイレクトや `&` background を含んでも allow に倒る (非機密
operand のとき)。

| コマンド | default | acceptEdits | auto | dontAsk | bypassPermissions |
|---|---|---|---|---|---|
| `grep foo README.md > /tmp/out`, `grep foo file >> /tmp/out`, `grep foo f >\| /tmp/out` (出力 redirect。0.25.0 から clobber 形も同扱い — 0.24.0 までは `\|` の分割で target 側 segment が opaque ask になっていた) | allow | allow | allow | allow | allow |
| `ls -la > /tmp/listing.txt`, `cat README.md > /tmp/out`, `head -5 README.md > /tmp/x` | allow | allow | allow | allow | allow |
| `wc -l README.md > /tmp/count`, `file README.md > /tmp/x`, `stat README.md > /tmp/x` | allow | allow | allow | allow | allow |
| `grep foo README.md \| wc -l > /tmp/count` (pipe + redirect、全 segment が allow-list) | allow | allow | allow | allow | allow |
| `grep foo file.txt &` (background) | allow | allow | allow | allow | allow |
| `grep foo > .env` (機密 redirect target、operand scan で deny 固定) | **deny** | **deny** | **deny** | **deny** | **deny** |
| `grep SECRET .env > out.txt` (機密 operand、operand scan で deny 固定) | **deny** | **deny** | **deny** | **deny** | **deny** |
| `grep foo < .env` (`<` hard-stop、allow-list でも ask 維持) | ask | ask | **allow** | ask | **allow** |
| `grep foo $(find . -name x)` (`$()` hard-stop、allow-list でも ask 維持) | ask | ask | **allow** | ask | **allow** |

allow-list **外** の first_token (`awk`, `sed`, `find`, `xargs`, `parallel`,
`echo`, `bash`, `eval`, `sudo` 等) は依然「Bash handler — 静的解析不能」表に
従う。`awk '{print}' f > out`, `sed s/x/y f > out`, `find . > files.txt`,
`echo foo > out.txt` などはすべて ask 維持。

## Bash handler — metadata-only first_token (0.14.0 新設, 全 mode で allow)

`first_token` が `_METADATA_ONLY_FIRST_TOKENS` (`ls tree stat file du df test wc
basename dirname realpath readlink echo printf`、0.19.0 から `chmod chown chgrp
touch` も) に該当する segment、または `git check-ignore` / `git ls-files` /
`git rm --cached` (subcommand 直書き形、`rm` は `--cached` 付きのみ。0.19.0) は、
**operand の内容を stdout に出さない** ため operand scan をスキップして allow に倒す。機密 path が
operand に居ても、出力はファイル名・属性・件数・パス文字列のみで値は LLM
コンテキストに載らない (思想 1 の射程外)。`git status` は `-v` / `--verbose` が
staged diff (機密の旧値/新値) を出すため allowlist から **除外** (裸の
`git status` は機密 operand が無いため operand scan で allow に倒れる)。

> **「option が deny を決める」ようには書かない (0.33.0 で全条件付きコマンドを
> 実測して統一)。** 以下の「除外」はすべて **metadata-only の allow-list から
> 外して operand scan に回す**という意味で、deny になるのは **operand に機密
> path 候補がある形だけ**。option / action が単独で deny を決める経路は無い。
> 実測は「実測ログ (条件付き metadata-only)」節。

`find` は **条件付き**: `-exec` / `-execdir` / `-ok` / `-okdir` / `-delete` /
`-fprint*` / `-fls` (`_FIND_DANGEROUS_ACTIONS`) を含まない場合のみ metadata-only。
`find -exec cat .env ';'` のように `cat` を実行して内容を出力する形は metadata-only
から除外し、**operand scan に回す** (Codex P1, 0.14.0)。deny になるのは operand に
機密 path 候補がある形 (`find . -name .env -exec cat .env ';'` /
`find . -name .env -delete`) だけで、`find . -name list.txt -delete` や
`find . -delete` は allow。

`file` / `wc` / `du` / `tree` も **条件付き**: operand の **中身** をファイル名
リストとして読み echo するオプション (`file -f` / `--files-from`、
`wc`/`du` の `--files0-from`、`tree --fromfile` = `_METADATA_CONTENT_READING_OPTS`)
を含む場合は metadata-only から除外し、**operand scan に回す**。`file -f .env` は
`.env` の各行を `<行>: cannot open` でエラー出力するため実値が漏れる
(Codex P2 第2弾, 0.14.0)。deny になるのは operand に機密 path 候補がある形
(`file -f .env` / `wc --files0-from=.env`) だけで、`file -f list.txt` /
`wc --files0-from=list.txt` / `wc --files0-from=-` / `tree --fromfile list.txt`、
および option だけで operand が無い形 (`file -f` / `wc --files0-from`) は allow。
**リスト読込 option が指す先が機密でも、リストの中身として現れる path は静的に
読まないので判定材料にならない** (`file -f list.txt` の `list.txt` が機密 path を
1 行だけ含んでいても allow)。

`git ls-files` も **条件付き**: plain な `git ls-files .env` / `--error-unmatch`
は名前一覧のみなので allow 維持。`-s` / `--stage` / `--format` は blob object
name (= 内容の安定した指紋) を出せるため metadata-only から除外し、**operand scan に
回す** (Codex P2 第3弾, 0.14.0)。deny になるのは operand に機密 path 候補がある形
(`git ls-files -s .env`) だけで、`git ls-files -s` 単体や
`git ls-files -s README.md` は allow。

`git rm` は **`--cached` 付きのみ** metadata-only (0.19.0):
index からの除去だけで実ファイルは残り、出力は `rm '<path>'` の path 文字列のみ。
`--cached` は `--` より前の完全一致。`--pathspec-from-file=<file>` は operand
の中身を pathspec として読み不一致行を `fatal: pathspec '<行>' did not match` で
echo するため metadata-only から除外し、**operand scan に回す** (`file -f` と
同クラス)。plain `git rm` も作業ツリー削除 (破壊操作) なので同じく除外して
**operand scan に回す**。いずれも deny になるのは operand に機密 path 候補がある形
(`git rm .env` / `git rm --cached --pathspec-from-file=.env`) だけで、
`git rm list.txt` / `git rm --cached --pathspec-from-file=list.txt` や operand の
無い `git rm` 単体は allow (= plain `git rm` が無条件 deny になるわけではない)。
git は long option の **一意な接頭辞** を受理する
(`--no-cach` = `--no-cached` で後勝ちにより作業ツリーも削除) ため、危険な
option を exact-token で deny-list しても省略形がすり抜ける。よって **既知の
安全な option (`--force` / `--dry-run` / `--quiet` / `--ignore-unmatch` /
`--sparse`、短縮 `-f -n -r -q` と束ね) 以外が 1 つでもあれば index-only と見なさず
通常経路 (operand scan → 機密 operand なら deny) に倒す** (fail-closed、Codex
review P1)。`--cache` のような `--cached` 自体の省略形も展開せず保守側
(= operand scan へ。機密 operand があれば deny、`git rm --cache list.txt` は allow)。
`chmod` / `chown` / `chgrp` / `touch` は内容を読む
option が存在しない (`--reference=RFILE` / `-r RFILE` は metadata のみ) ため
無条件で metadata-only。いずれも両 hook の reason が次善策として案内するコマンド
で、0.18.0 までは自分で deny していた (自己矛盾)。

| コマンド | default | acceptEdits | auto | dontAsk | bypassPermissions |
|---|---|---|---|---|---|
| `ls -la .env`, `stat .env`, `file .env`, `du -h .env`, `tree .env` | allow | allow | allow | allow | allow |
| `find . -name .env`, `find . -name '.env*'` (アクション無し → 内容は出ない) | allow | allow | allow | allow | allow |
| `find . -name .env -printf '%p'` (`-printf` は stdout への metadata 出力) | allow | allow | allow | allow | allow |
| `wc -l .env` (計数のみ), `test -f .env` (存在確認) | allow | allow | allow | allow | allow |
| `echo .env`, `printf '%s' .env` (引数文字列の表示のみ) | allow | allow | allow | allow | allow |
| `realpath .env`, `readlink -f .env`, `basename /app/.env` | allow | allow | allow | allow | allow |
| `git check-ignore -v .env`, `git ls-files .env`, `git ls-files --error-unmatch .env`, `git status` (裸) | allow | allow | allow | allow | allow |
| `git rm --cached .env`, `git rm --cached -- .env`, `git rm -r --cached dir/.env`, `git rm -rf --cached dir/.env`, `git rm --cached --force --quiet .env`, `git rm --cached .env && git commit -m untrack` (index からの除去のみ、実ファイルは残る。0.19.0) | allow | allow | allow | allow | allow |
| `chmod 600 .env`, `chmod --reference=.env other`, `chown user .env`, `chgrp staff .env`, `touch .env`, `touch -r .env other` (属性 / timestamp 操作、内容は出ない。0.19.0) | allow | allow | allow | allow | allow |
| `git status -v -- .env`, `git status --verbose .env` (staged diff で旧/新値 echo) | **deny** | **deny** | **deny** | **deny** | **deny** |
| `ls -la .env > /tmp/x` (read operand 機密でも書込み先が非機密 → metadata allow) | allow | allow | allow | allow | allow |
| `find . -name .env -exec cat .env ';'` (`-exec` で内容露出可) | **deny** | **deny** | **deny** | **deny** | **deny** |
| `find . -name .env -delete` (`-delete` 副作用), `find ... -fprintf` (書込み) | **deny** | **deny** | **deny** | **deny** | **deny** |
| `file -f .env`, `file --files-from=.env` (各行を名前扱いしエラーに echo) | **deny** | **deny** | **deny** | **deny** | **deny** |
| `wc --files0-from=.env`, `du --files0-from=.env`, `tree --fromfile .env` | **deny** | **deny** | **deny** | **deny** | **deny** |
| `find . -name list.txt -delete`, `find . -delete`, `find . -name list.txt -exec cat list.txt ';'`, `find . -name list.txt -fls out.txt` (0.33.0 実測: 危険 action があっても operand が非機密なら operand scan で allow) | allow | allow | allow | allow | allow |
| `file -f list.txt`, `file --files-from=list.txt`, `wc --files0-from=list.txt`, `du --files0-from=list.txt`, `wc --files0-from=-`, `tree --fromfile list.txt` (0.33.0 実測: リスト読込 option があっても operand が非機密なら allow。リストの**中身**は静的に読まないので判定材料にならない) | allow | allow | allow | allow | allow |
| `file -f`, `file --files-from`, `wc --files0-from`, `tree --fromfile` (0.33.0 実測: option だけで operand 無し → 機密候補が無く allow) | allow | allow | allow | allow | allow |
| `file .env`, `wc -l .env`, `du -sh .env`, `tree .env` (通常形、内容は出ない) | allow | allow | allow | allow | allow |
| `git ls-files -s .env`, `git ls-files --stage .env`, `git ls-files --format='%(objectname)' .env`, `git ls-files --format="%(objectname)" .env`, `git ls-files -sz .env` (blob object name = 内容の指紋。単一クォート形は 0.18.0、二重クォート形は 0.25.0 の quote-aware 化で表どおり deny に到達。無クォート形は実 bash で syntax error になる形なので hard-stop の ask / allow のまま) | **deny** | **deny** | **deny** | **deny** | **deny** |
| `ls > .env`, `ls >.env`, `stat x 1> .env`, `ls &> .env` (機密 path への redirect 書込み = 破壊的) | **deny** | **deny** | **deny** | **deny** | **deny** |
| `ls '>.env'`, `ls \>.env` (0.25.0: クォート / エスケープ済みの `>` は redirect ではなく「`>.env` という名前のファイル」の operand。0.24.0 までは fused redirect と誤認して deny) | allow | allow | allow | allow | allow |
| `ls >\| .env`, `tree >\| .env`, `stat x >\| .env`, `wc -l f >\| .env`, `ls >\|.env`, `ls 2>\| .env`, `ls 12>\|.env` (0.25.0: `>\|` clobber 上書きは noclobber を明示的に無視する破壊的 truncate。metadata-only ∩ safe_read の first_token 全般で `>` 形と同じ deny。0.24.0 までは `\|` が segment 分割で pipe として割られ全 mode allow に素通り) | **deny** | **deny** | **deny** | **deny** | **deny** |
| `ls > ".env"`, `ls >".env"`, `ls -la >\| ".env"`, `ls -la >\|".env"`, `stat x >\| '.env'`, `ls 2>\| ".env"` (0.25.0: target のクォートは quote removal されるだけで書込み先は変わらない。安全 target の剥離が quote-aware になっても機密 target の deny は維持) | **deny** | **deny** | **deny** | **deny** | **deny** |

> **metadata-only ∩ safe_read の redirect 書込み (Codex P2, 0.14.0)**: `ls` /
> `stat` / `wc` / `file` / `du` / `df` / `tree` は metadata-only かつ safe_read の
> ため residual metachar 判定を skip する。`ls > .env` のように機密 path へ
> redirect 書込みする形は内容露出こそ無いが `.env` を truncate する破壊的書込み
> なので、`_sensitive_redirect_target` で検出して **deny** に倒す (Edit/Write の
> 機密書込み deny と整合)。`>.env` / `>>.env` の fused 形も対応。`>\|` clobber
> override も 0.25.0 から同じ deny (splitter が `>\|` を 1 演算子として読む —
> 0.24.0 までは `\|` が pipe として割られ target が別 segment に落ちて全 mode
> allow だった)。read operand のみ機密で書込み先が非機密な
> `ls -la .env > /tmp/x` は allow 維持 (内容も破壊もしない)。
| `cat .env`, `head .env`, `grep KEY .env`, `od -c .env` (内容出力系は対象外) | **deny** | **deny** | **deny** | **deny** | **deny** |
| `cp .env /tmp/x`, `mv .env /tmp/x` (複製で漏洩面が広がるため対象外) | **deny** | **deny** | **deny** | **deny** | **deny** |
| `git show HEAD:.env`, `git diff .env`, `git add .env` (内容出力 / index 追加) | **deny** | **deny** | **deny** | **deny** | **deny** |
| `git rm .env`, `git rm -f .env`, `git rm .env -- --cached`, `git rm --cached --no-cached .env` (`--cached` 無し / 後勝ちの否定 = 作業ツリー削除。`--` 以降は pathspec) | **deny** | **deny** | **deny** | **deny** | **deny** |
| `git rm --cached --pathspec-from-file=.env`, `git rm --cached --pathspec-from-file .env` (中身を pathspec として読み不一致行を echo) | **deny** | **deny** | **deny** | **deny** | **deny** |
| `git rm --cached --no-cach .env`, `git rm --cached --pathspec-from-fil .env`, `git rm --cache .env`, `git rm --cached -h .env` (未知 / 省略形の option は fail-closed で通常経路 = operand scan へ。機密 operand `.env` があるので deny。Codex review P1) | **deny** | **deny** | **deny** | **deny** | **deny** |
| `git -C /repo rm --cached .env` (global option 前置は保守的に対象外) | **deny** | **deny** | **deny** | **deny** | **deny** |
| `git rm list.txt`, `git rm`, `git rm --cached --pathspec-from-file=list.txt`, `git rm --cache list.txt`, `git rm --cached -h list.txt`, `git ls-files -s list.txt`, `git status -v -- list.txt`, `git -C /repo rm --cached list.txt` (0.33.0 実測: metadata-only から除外されても operand が非機密なら operand scan で allow。plain `git rm` が**無条件 deny なのではない**) | allow | allow | allow | allow | allow |
| `git -C /repo check-ignore .env` (global option 前置は保守的に対象外) | **deny** | **deny** | **deny** | **deny** | **deny** |
| `echo KEY=val > .env`, `echo KEY=val >\| .env` (echo は safe-read 外: residual `>` が先に効き ask 維持。clobber 形も同じ) | ask | ask | **allow** | ask | **allow** |
| `chmod 600 x > .env`, `touch x > .env` (chmod / touch も safe-read 外: residual `>` が先に効き ask 維持。0.19.0 で緩めていない) | ask | ask | **allow** | ask | **allow** |
| `find . -name .env -exec cat {} +` (`{}` hard-stop が先に効き ask 維持) | ask | ask | **allow** | ask | **allow** |
| `find . -name .env > /tmp/x` (find は safe-read 外: residual `>` で ask 維持) | ask | ask | **allow** | ask | **allow** |

### 実測ログ (条件付き metadata-only)

0.14.0〜0.19.0 の記述は「危険な option / action が deny を決める」と読める簡略
表現だった (0.25.0 の `git ls-files` 訂正と同型)。**0.33.0 で 60 形を実プロセスで
分類し直し**、全コマンド系が同一構造であることを確認したうえで上の記述に揃えた。
判定は 1 セルも変えていない (docs の訂正のみ)。

| 日付 | 対象 | 測った形 | 結果 |
|---|---|---|---|
| 2026-09-19 | `file -f` / `--files-from`、`wc`/`du` の `--files0-from`、`tree --fromfile` | 機密 operand 有 / 非機密 operand / operand 無し / 混在 (計 20 形) | 機密 operand ありのみ deny。**option の有無単独では判定が動かない** |
| 2026-09-19 | `git rm` (plain / `--cached` / `--pathspec-from-file` / 未知・省略形 option / `git -C` 前置) | 機密 operand 有 / 非機密 operand / operand 無し (計 25 形) | 同上。plain `git rm` も `git rm list.txt` は allow |
| 2026-09-19 | `find` の `_FIND_DANGEROUS_ACTIONS` (`-delete` / `-exec` / `-fls`)、`git ls-files -s` / `--format`、`git status -v` | 機密 operand 有 / 非機密 operand / operand 無し (計 15 形) | 同上 (横断確認。記述は既に正しかった `git ls-files` / `git status` を含む) |

## Bash handler — 静的解析不能 (三態判定)

> **0.33.0 注記 (判定は不変)**: 下表の **allow セル** (autonomous mode で
> `ask_or_allow` が allow に倒れた行) のうち、**コマンド文字列に機密パターン
> らしい token を含むもの**では、`hookSpecificOutput.additionalContext` に
> 「静的解析では機密パスの有無を判定できないコマンドを autonomous mode のため
> 確認なしで通した」旨の固定 1 文が載る。`permissionDecisionReason` は公式仕様で
> allow / ask のときユーザーにしか出ないため、Claude に届く唯一のチャネルがこれ。
> **`permissionDecision` は出さない**ので許可の強さは変わらず、上表・下表の
> セルも 1 つも変わらない (内訳は
> [DESIGN.md](./DESIGN.md#lenient-allow-の開示-additionalcontext0330))。
> 静的に「機密でない」と確定した allow (operand scan の通過 / metadata-only) には
> 付かない。機密らしい token を含まない lenient allow (`bash -c 'date'` /
> `cat *.log`) も素の allow のままで、note は付かない — lenient allow は全 Bash
> 呼出の 4 割強という高頻度経路なので、**同じセル内でも開示の有無は分かれる**
> (絞りの判定基準は DESIGN.md の「対象の絞り」)。

> **0.11.0 (F1) 注記**: 以下は command を構成する全 segment がいずれも静的
> 解析不能 (hard-stop / shell keyword / opaque wrapper / shlex 失敗) な場合に
> のみ ask に倒る。0.11.0 から hard-stop は **segment 単位で再評価** されるため、
> 1 segment でも literal match があれば deny に到達する
> (`head .env || cat $X || echo done` 等は機密確定 match 表に分類)。
> 攻撃シナリオ `cat <(echo \(\)) < .env` は全 segment が hard-stop となるため
> 引き続き ask 扱い (思想 1 整合)。

| コマンド | default | acceptEdits | auto | dontAsk | bypassPermissions |
|---|---|---|---|---|---|
| `cat $X`, `cat "$X"`, `cat $(echo .env)` (動的展開) | ask | ask | **allow** | ask | **allow** |
| `cat $(pwd)/.env`, `cat ${X:-fallback}/.env`, `$PAGER .env`, `cat $1/.env`, `` cat `pwd`/.env `` (0.25.0 の救済 scan 対象外: コマンド置換・複合展開・positional 変数が残る / first token が変数。**`cat $X.env` / `cat $A/$B.env` は 0.34.0 の `*.env` 追加で deny 表へ移動**) | ask | ask | **allow** | ask | **allow** |
| `cat << EOF ... EOF`, `cat <(cat .env)`, `cat <&2` | ask | ask | **allow** | ask | **allow** |
| `cat < .env`, `cat<.env`, `cat 0< .env`, `cat < ".env"` (`<` 入力リダイレクト, 0.7.0 で格下げ) | ask | ask | **allow** | ask | **allow** |
| `cat <<< '.env'` (herestring, literal 渡し) | ask | ask | **allow** | ask | **allow** |
| `(cat .env)`, `{ cat .env; }` (グループ化) | ask | ask | **allow** | ask | **allow** |
| `for i in 1; do cat .env; done`, `if true; then cat .env; fi` | ask | ask | **allow** | ask | **allow** |
| `while cat .env; do pwd; done`, `coproc cat .env` | ask | ask | **allow** | ask | **allow** |
| `time cat .env`, `! cat .env`, `exec cat .env`, `eval cat .env` | ask | ask | **allow** | ask | **allow** |
| `echo foo > out.txt`, `echo foo > '&2'` (allow-list 外 first_token + redirect) | ask | ask | **allow** | ask | **allow** |
| `find . -name '*.py' > files.txt` (allow-list 外 + redirect、副作用判定が複雑なため未組込) | ask | ask | **allow** | ask | **allow** |
| `/bin/cat .env`, `./cat`, `../bin/cat .env` (任意 path exec, 0.8.0 で opaque 統一) | ask | ask | **allow** | ask | **allow** |
| `/usr/bin/env FOO=1 cat .env`, `/bin/command cat .env` (任意 path exec, 0.8.0 で格下げ) | ask | ask | **allow** | ask | **allow** |
| `bash -c "cat .env"`, `sh -c "..."`, `zsh -c "..."` | ask | ask | **allow** | ask | **allow** |
| `sudo cat .env`, `xargs -a .env cat` | ask | ask | **allow** | ask | **allow** |
| `python -c "..."`, `node -e "..."` | ask | ask | **allow** | ask | **allow** |
| `echo "$(cat .env)"` (ダブルクォート内は展開されるため hard-stop 維持) | ask | ask | **allow** | ask | **allow** |
| `cat \'$(cat .env)\'` (クォート外の `\'` は quote を開かないので `$(` が hard-stop) | ask | ask | **allow** | ask | **allow** |
| シングルクォート内に **生の CR バイト** を含む形 (例: `awk '{print}` + CR + `' .env`)。`\r` はクォート内でも hard-stop | ask | ask | **allow** | ask | **allow** |
| `awk '{print} .env` (未終端クォート。0.18.0 では hard-stop を抜けた先の shlex 失敗で ask に倒れる = 到達経路が新しい) | ask | ask | **allow** | ask | **allow** |
| `env cat .env`, `env FOO=1 cat .env`, `env -i cat .env`, `env -u HOME cat .env` (`env`, 0.8.0 で opaque 統一) | ask | ask | **allow** | ask | **allow** |
| `command cat .env`, `command -p cat .env`, `command -- cat .env` (`command`, 0.8.0 で opaque 統一) | ask | ask | **allow** | ask | **allow** |
| `builtin cat .env`, `nohup cat .env`, `nohup command cat .env` (`builtin` / `nohup`, 0.8.0 で opaque 統一) | ask | ask | **allow** | ask | **allow** |
| `FOO=1 cat .env`, `FOO=1 BAR=2 cat .env` (env-assignment prefix, 0.8.0 で格下げ) | ask | ask | **allow** | ask | **allow** |
| `gawk '@include ".env"'`, `gawk '@load "filefuncs"'` (0.34.0: プログラム文字列から awk ソース / 共有ライブラリを読み込む構文。operand が 1 つも無くてもファイルが開かれるので `-f` と同型。**allow → ask の判定変更**。語境界まで見るので `awk '/x@loader/ {print}'` / `awk '{print "a@loadb"}'` は allow のまま) | ask | ask | **allow** | ask | **allow** |
| `cat .env.*`, `cat .env.example*`, `cat *.log` (dotenv stem 不一致 glob, 0.8.0 で格下げ) | ask | ask | **allow** | ask | **allow** |
| `cat id_rsa*`, `cat id_*`, `cat *.key`, `cat cred*.json` (rules 候補列挙撤廃, 0.8.0 で格下げ) | ask | ask | **allow** | ask | **allow** |
| `cat '.env` (shlex 失敗) | ask | ask | **allow** | ask | **allow** |

## Bash handler — ポリシー欠如 / 内部失敗

| ケース | default | acceptEdits | auto | dontAsk | bypassPermissions |
|---|---|---|---|---|---|
| `patterns.txt` 読込失敗 | **deny** + stderr | **deny** + stderr | **deny** + stderr | **deny** + stderr | **deny** + stderr |
| empty command / rules 空 | allow | allow | allow | allow | allow |

## Edit/Write handler

| ケース | default | acceptEdits | auto | dontAsk | bypassPermissions |
|---|---|---|---|---|---|
| 既存 `.env` を Edit/Write | **deny** (hook 到達なし: Read 前提) | **deny** | **deny** | **deny** | **deny** |
| **新規** `.env` を Write (作成) | **deny** | **deny** | **deny** | **deny** | **deny** |
| `.env.example` / `config.template` を Edit/Write | allow | allow | allow | allow | allow |
| path 最終要素が symlink (機密一致) | **deny** | **deny** | **deny** | **deny** | **deny** |
| path 最終要素が special (FIFO/socket/device) | **deny** | **deny** | **deny** | **deny** | **deny** |
| path 最終要素が directory (`.env` がディレクトリの構成、内部バックログ) | **deny** | **deny** | **deny** | **deny** | **deny** |
| 親ディレクトリが symlink / 特殊 / 不在 | ask | ask | ask | ask | **deny** |
| patterns.txt / normalize / stat 失敗 | ask | ask | ask | ask | **deny** |

> 0.20.0 (E6) で deny reason の**文面**を書き込み先の状態
> (新規 / 既存上書き / symlink / special) で 4 分岐、内部バックログで
> directory を special から分離し 5 分岐にしたが、**上表の判定は
> 1 セルも変わっていない**。文面の内訳は
> [DESIGN.md](./DESIGN.md#状況別の-deny-文面-0200-e6) を参照。

## Grep handler (0.34.0 新設)

`tool_input` の `path` と `glob` だけを見る (`pattern` / `output_mode` /
`type` / `head_limit` / `-i` / `-n` は判定に使わない)。`path` は Read
handler と、`glob` は **Bash の operand glob と同じ三態** (deny /
`ask_or_allow` / allow) で判定する。例外経路だけが Read handler と同じ
`ask_or_deny`。

**`ask` を作らないのはディレクトリ走査だけ** (`path` がディレクトリ /
未指定)。0.34.0 の初版は `glob` にも「`ask` は作らない」を適用していたが、
それだと同じ意図の Bash operand より緩く、しかも Grep が呼ばれる条件の 1 つが
「Bash が deny されている」なので、**Bash の ask が効かない状況でだけ Grep が
使われ、そこで Grep はより緩い**という順序になっていた。

> **`Grep` ツールは macOS / Linux の既定では tool set に載らない** (公式
> tools reference 逐語: "On macOS, Linux, and WSL, Claude Code leaves Glob and
> Grep out of the default tool set, and Claude searches with `find` and `grep`
> through the Bash tool instead")。実際に呼ばれるのは **Windows 既定** /
> `--tools` `--allowedTools` で明示指名 / Bash が deny されている /
> subagent の tools に Grep があって Bash が無い場合。つまりこの handler は
> 「第一級の読み取り経路を塞ぐ」ものではなく、**Bash 経由の `grep` と判定を
> 揃えるための対称性**の対応 (0.34.0 で Windows の無条件 deny を撤去したので、
> Windows 既定の経路が実際に意味を持つようになった)。

| ケース | default | acceptEdits | auto | dontAsk | bypassPermissions |
|---|---|---|---|---|---|
| `path` 未指定・`glob` 未指定 | allow | allow | allow | allow | allow |
| `path` が機密名の**通常ファイル** (`.env` / `/abs/dir/.env` / `production.env`) | **deny** | **deny** | **deny** | **deny** | **deny** |
| `path` が `~` 始まり・前後に空白付きで、展開すると上の行に当たる (`~/keys/server.pem` / `" .env"` / `"/abs/dir/.env "`。0.36.8) | **deny** | **deny** | **deny** | **deny** | **deny** |
| Windows で `path` が Git Bash の表記 (`/c/...`) で、`C:\...` に読み替えると「機密名の**通常ファイル**」の行に当たる (`/c/Users/u/proj/.env`。0.36.11) | **deny** | **deny** | **deny** | **deny** | **deny** |
| `path` が非機密ファイル / 機密名の**ディレクトリ** (`python -m venv .env` 構成) / 存在しない path | allow | allow | allow | allow | allow |
| `path` が機密名の symlink | ask | ask | ask | ask | **deny** |
| `path` が機密名の特殊ファイル (FIFO/socket/device) | ask | ask | ask | ask | **deny** |
| `path` の lstat 失敗 (権限/IO) | ask | ask | ask | ask | **deny** |
| `glob` が literal で機密名 (`.env` / `.npmrc` / `id_rsa`) | **deny** | **deny** | **deny** | **deny** | **deny** |
| `glob` が dotenv stem に一致しうる (`.env*` / `**/.env` / `.en?` / **`*.env`** / `[.]env` / `?env` / `*env` / `*.envrc` / `sub/*.env`) — **ripgrep (gitignore 流) の意味論で先頭ドットは特別扱いされない** | **deny** | **deny** | **deny** | **deny** | **deny** |
| `glob` のブレース分岐が上の 2 つに当たる (`{.env,*.py}` / `.en{v,x}` / `{id_rsa,notes.txt}`) | **deny** | **deny** | **deny** | **deny** | **deny** |
| `glob` を空白・波括弧の外のカンマで分けた片のどれかが上の 3 つに当たる (`*.txt,.env` / `*.py .env` / `.env ` / `.npmrc,` / `*.{txt,py},.env`。`!` で始まる片 (除外) は除く。0.36.9) | **deny** | **deny** | **deny** | **deny** | **deny** |
| 片のバックスラッシュのエスケープを解いた形が上の 4 つに当たる (`\.npmrc` / `.np\mrc` / `id_rs\a` / `*\.env` / `\.env*` / `{\.env,x}`。macOS / Linux のみ。0.36.10) | **deny** | **deny** | **deny** | **deny** | **deny** |
| `glob` がそれ以外の**ワイルドカード**を含む (`*.py` / `*.pem` / `id_rsa*` / `*.{ts,tsx}` / `{a,b}`)、および basename 側が `*` / `**` だけの走査 glob (`*` / `src/**` — 絞り込みではなく走査そのものなので、ディレクトリ走査と同じ露出。deny にするとディレクトリ走査より厳しくなり整合しない) | ask | ask | **allow** | ask | **allow** |
| `glob` が非機密の **literal** (`README.md` / `src/main.py`) | allow | allow | allow | allow | allow |
| `glob` が除外の指定 (`!` で始まる片) だけ、または文字列全体の読みが除外の片だけで機密名に当たる (除外の片のどれかが単独で機密名に当たり、除外の片だけを並べた文字列でも当たる。`!.env` / `a.txt,!.env` / `!**/.env` / `!x.pem` / `!.env,!x.pem` / `rsa !x.key`。0.36.12。0.36.11 までは全 mode で deny)。残りの片が ask の形 (`*.py,!sub/.env`) は ask の行、全体の読みが ask の形 (`!*.py` / `!.env*`) は ask のまま。除外でない片との連結でだけ当たる形 (`credentials,!x.json` / `.env.example,!node_modules` / `credentials,!x.pem,!x.json`) は 0.36.11 と同じ deny | allow | allow | allow | allow | allow |
| `glob` のブレースが閉じていない / 分岐が上限超 (`{.env,x` / `{a,b}`×9) | ask | ask | **allow** | ask | **allow** |
| `patterns.txt` 読込失敗 | ask + stderr | ask | ask | ask | **deny** + stderr |
| `path` の normalize 失敗 / handler 内例外 | ask | ask | ask | ask | **deny** |

> **`glob` の三態は Bash の glob 行と 1:1** (0.34.0 のマージ前レビュー
> P2-3、ユーザー判定)。**ただし先頭ドットの扱いだけ Bash と違う**: Bash の
> `cat *.env` は shell の pathname expansion で `.env` に展開されないので ask だが、
> Grep の `glob` は ripgrep (gitignore 流) が解釈し `rg -g '*.env'` / `-g '[.]env'`
> は `.env` を検索する (ripgrep 15 実測、マージ前レビューの指摘)。そのため Grep は
> `dotglob=True` で判定し、`*.env` / `[.]env` / `?env` / `*env` は deny になる。上の ask 行は Bash handler の
> 「[静的解析不能 (三態判定)](#bash-handler--静的解析不能-三態判定)」の
> `cat id_rsa*` / `cat *.log` / `cat .env.*` の行と同じセル構成で、判定関数
> (`_glob_operand_is_dotenv_match` / `_has_glob`) も同じものを使う。
>
> **揃え先は Bash の positional operand**: Grep の `glob` は「検索対象を絞る
> filter」なので Bash での真の同型は `grep -rn X --include='*.py' .`
> (実測 **allow**) とも読めるが、判定境界は `grep -rn X *.py` (実測 ask) 側、
> つまり**過剰 ask 側**に倒した。`*.py` のような無害な glob も default では
> ask になる (autonomous では allow)。
>
> **ブレース展開は Grep 側だけの扱い**: Claude Code の `glob` は
> `"*.{ts,tsx}"` を解釈するが、Bash 側には同等の機構が無い (`{` は hard-stop
> metachar として `ask_or_allow` に倒れるだけで展開しない)。Grep は分岐を
> 展開して**各分岐で**判定し、最も強い結論を採る (deny > ask > allow) ため
> **deny 方向にしか動かない**。`{` 自体をワイルドカードと見なすので、分岐が
> 全部 literal 非機密 (`{a,b}`) でも ask 止まり (Bash の `cat {a,b}` = ask と
> 同じ結論)。展開できない形 (閉じていない / `{` が 8 個超 / 分岐 64 超) も ask。
>
> **`glob` は Claude Code と同じ片に分けてから判定する** (0.36.9): Claude Code
> (2.1.334) の Grep は `glob` を空白 (JavaScript の `\s`) で分け、`{` と `}` を含む
> 片は波括弧の外のカンマで (エスケープと `[...]` の中のカンマは数えない)、それ以外の
> 片はカンマで分けて、片ごとに `--glob` を ripgrep に渡す。各行の「`glob` が〜」は
> 片ごとに読み、最も強い結論を採る (`*.py,*.ts` は ask、`README.md,a.txt` は allow)。
> `!` で始まる片は ripgrep の除外で検索対象を足さないので、片としては判定しない
> (`*.py,!.env` は ask)。deny の文面と除外の案内は、当たった片を名指す。0.36.8 までは
> 文字列全体を 1 つの glob と読んでいたので、`*.txt,.env` / `*.py .env` は ask (auto で allow)、`.env ` /
> `.npmrc,` は全 mode で allow になり、`.env` の一致行が返っていた。明示した `--glob`
> は `.gitignore` を上書きするので、gitignore 済みの `.env` も返る (nested の claude で
> 実測。リポジトリの root を走査する Grep は gitignore 済みの `.env` を返さなかった
> ので、この形はディレクトリ走査より露出が大きい)。文字列全体を 1 つの glob とした
> ときの deny と ask も和に入れる (`credentials,a.json` は片では当たらないが deny の
> まま) ので、0.36.8 の deny と ask は外れない。ただし除外の片だけで当たった deny は
> 除く (次の段落)。
>
> **除外の片だけで当たる全体の読みは deny にしない** (0.36.12): 0.36.11 までは、文字列
> 全体の読みが `!.env` を `*.env` に当たる名前と読み、`!.env` 単独・`a.txt,!.env`・
> `!**/.env`・`!x.pem` が全 mode で deny、除外の案内も `!!.env` を勧めていた。ripgrep の
> `--glob '!x'` は x を検索から外す指定で、検索対象を足さない。全体の読みが deny で、
> 片が全部除外のとき、または除外の片だけで当たるとき (除外の片のどれかが単独で機密名に
> 当たり、除外の片だけを並べた文字列 (`a.txt,!.env` → `!.env`) でも全体の読みが当たる)
> は、除外の片をその直前の区切りと一緒に除いた文字列 (`a.txt,!.env` → `a.txt`) で全体の
> 読みをやり直し、空なら名前として判定しない。除いても当たる形 (`credentials,!x.pem,a.json`
> → `credentials,a.json`) は deny のままで、文面と除外の案内は除いた後の形を名指す (`!` で
> 始まらないので `!!` を勧めない)。それ以外の deny は読み直さず、判定も文面も 0.36.11 と
> 同じ: 除外の片を単独で読んでも当たらず、除外でない片との連結でだけ当たる形
> (`credentials,!x.json` が `credentials*.json` に、`.env.example,!node_modules` が末尾の
> `.example` を失って `.env.*` に当たる。除外の片の無い `credentials,x.json` /
> `.env.example,a.txt` と同じ deny) と、機密名の除外の片はあっても除外の片だけの文字列では
> 当たらない形 (`credentials,!x.pem,!x.json`)。全体の読みが ask の形 (`!*.py` /
> `a.txt,!*.py`) は 0.36.11 と同じ ask (外したのは deny だけ)。rg 16.0.0 の実測: 0.36.11 で
> deny・0.36.12 で deny でなくなる 8,018 の glob を、`--hidden` の有無と `.gitignore` の有無の
> 4 通りで流し、どれも「除外の片を除いた文字列の片だけで検索したとき」に返るファイルの
> 部分集合だった (除いた後が空なら `--glob` の無い走査 = ディレクトリ走査と同じで、除外した
> 名前以外の機密名のファイル (`.env.local` / `credentials.json` など) は返る。`!.env` と
> `a.txt,!.env` は `.env` を返さない)。
>
> **片は ripgrep と同じくエスケープを解いた形でも読む** (0.36.10): ripgrep は
> macOS / Linux で `\x` を「x そのもの」と読む (rg 16.0.0 実測: `--glob '\.npmrc'` /
> `'.np\mrc'` は gitignore 済みの `.npmrc` を返した)。0.36.9 までは `\.npmrc` /
> `\.netrc` / `id_rs\a` をバックスラッシュ込みの名前として読んで全 mode で allow、
> `*\.env` / `\.env*` は ask (auto で allow) だった (`\.env` / `server\.pem` は
> `*.env` / `*.pem` の `*` がバックスラッシュに一致して、たまたま deny)。解くのは
> `*?[]{},\` 以外の文字の前のバックスラッシュだけで、文字クラスの中は触らない
> (ripgrep もクラスの中ではエスケープと読まない。`[\!a]env` は ask のまま)。
> ワイルドカード・波括弧の記号の前を解くと ripgrep より広く読む (`\*.env` は
> `*.env` という名前だけを検索する) ので、その前のエスケープは 0.36.9 と同じ読み。
> 解く前の形の判定も和に入れるので、0.36.9 の deny と ask は外れない (利用者が
> `!.env` で除外していても `\.env` は解く前の形が `*.env` に当たって deny のまま)。
> Windows はバックスラッシュがパスの区切りなので解かない。
>
> **ディレクトリ走査は allow**: `path` がディレクトリのとき、その配下の機密
> ファイルの行が検索結果に混ざりうるが deny しない。Bash の `grep -r X .` と
> 同じ既知の限界として扱う (ここで deny すると `.env` という名前のディレクトリ
> (venv) がある repo で全検索が止まる)。**`ask` を作らないのはこの経路だけ**。
> gitignore 済みのファイルは、リポジトリの root を走査する Grep (`path` 無し /
> `.`) では返らないが、サブディレクトリを `path` に渡した Grep では返る (CLI
> 2.1.334 で実測。root の `.gitignore` が効いていない)。
>
> **lenient allow の開示 note は Bash と同じ絞りを通す**: `glob` が
> autonomous mode で allow に倒れたとき、`additionalContext` の 1 文
> (`LENIENT_ALLOW_CONTEXT`) は「glob が機密パターンらしい」ときだけ載る
> (`bash_handler._gate_lenient_note` を再利用。`*.pem` には載り `*.py` には
> 載らない)。判定は不変。
>
> **`path` は Grep が実際に検索するパスに展開してから判定する** (0.36.8):
> Claude Code は Grep の `path` をモデルが書いたまま hook に渡し、実行時に
> `~` / `~/` の展開と前後の空白の除去 (JavaScript の `trim` と同じ集合) を
> してから検索する (CLI 2.1.334 実測。Read / Edit / Write の `file_path` は
> 展開済みの絶対パスで hook に届く)。0.36.7 までは cwd に結合した存在しない
> パスとして allow し、ホームの下の機密ファイルの行が返っていた。`~user` は
> CLI と同じく展開しない (cwd 相対)。各行の「`path` が〜」は展開後のパスで読む。
> Windows では、`/` + 英字 1 文字 + `/` で始まる `path` も CLI と同じく Git Bash の
> 表記と読み、`/c/x` を `C:\x` に読み替える (0.36.11。CLI 2.1.334 の本体の読み。
> Windows の実機では未実測)。`/c`・`/cygdrive/c/...`・`//c/...` は CLI も読み替えない。
> 0.36.10 までは存在しないパスとして allow していた。macOS / Linux の CLI は読み替えない
> ので、判定は 0.36.10 と同じ。
>
> **`path` と `glob` は OR で評価する** (片方でも当たれば強い方を採る)。
> `path=ok.py, glob=.env` は deny、`path=sub, glob=*.py` は ask。
>
> **`output_mode` は判定に使わない**: `files_with_matches` でもファイル名は
> 漏れるが、それは「basename と鍵名は LLM に見える」という既存の非目的の範囲。
>
> **`.npmrc` の内容ゲート (Read / Stop) は Grep には効かない**: Grep は判定
> 時点でファイルを開いていないため、`.npmrc` は内容に依らず deny。開いて
> 判定する経路を足すのは Read と同じ読込を丸ごと足すことになるので採らない。
>
> **deny reason に minimal info は載せない** (同じ理由)。値も鍵名も出さず、
> 「Read ツールなら鍵名だけの要約が返る」と案内する。恒久除外レシピ
> (`patterns.local.txt`) は Bash / Edit と同じものが付く。
>
> テスト: `tests/test_grep_handler.py` (判定。`TestGrepPath` /
> `TestGrepPathAsCliExpands` /
> `TestGrepGlob::test_wildcard_glob_is_ask_or_allow` /
> `TestGrepGlobBraces` / `TestGrepGlobSplitLikeCli` / `TestGrepGlobExclusionsOnly` /
> `TestGrepGlobEscapes`) / `tests/test_e2e.py::TestE2EGrepHandler`
> (`__main__` dispatch と `hooks.json` の matcher 登録)。

## Stop handler

| ケース | 全 mode (Stop は permission_mode を使わない) |
|---|---|
| stdin が空 / 非 JSON / dict でない (0.32.0) | **exit 0 + stderr `envelope_unreadable: <kind>`** (fail-open。Stop は block しない)。`<kind>` は `empty` / `not_json` / `not_an_object` / `EOFError`。`OSError` はこの経路に来ず下の catch-all (`internal_error` + `systemMessage`) に回る |
| `stop_hook_active=true` かつ直前の Stop でこの hook が block した (0.36.0) | exit 0 (ループ防止) |
| `stop_hook_active=true` かつ `session_id` が無い / 不正 | exit 0 (ループ防止。印を持てないので 0.35 までと同じく一律) |
| `stop_hook_active=true` だが直前の Stop でこの hook は block していない (`/goal` などの継続、0.36.0) | 通常どおり判定する (下の行) |
| cwd が git 管理下でない | exit 0 |
| tracked でパターン一致 | `decision: block` (`.gitignore` 済みでも) |
| untracked でパターン一致 + `.gitignore` 未登録 | `decision: block` |
| tracked / untracked の `.npmrc` + 認証行なし (0.34.0) | **報告しない** (Read handler と同じ内容ゲート) |
| tracked / untracked の `.npmrc` + 認証行あり (0.34.0) | `decision: block` (従来どおり) |
| `.npmrc` が読めない / decode 不能 / 64KiB 超 / 通常ファイルでない (0.34.0) | `decision: block` (fail-closed) |
| `production.env` / `local.env` など `*.env` (0.34.0) | `decision: block` |
| 現在の (status, path) 集合 ⊆ 同一 session で報告済みの集合 (= 新規ファイル無し。0.19.0) | exit 0 (`session_id` が無い / 不正なら従来通り block) |
| 新しい機密ファイルが増えた / untracked → tracked に変わった (0.19.0) | `decision: block` (再通知し、報告済み集合を更新) |
| patterns.txt 読込失敗 | **exit 0 + stderr warning** (fail-open) |
| handler 内未捕捉例外 (0.30.0) | **exit 0 + stderr `internal_error` + `systemMessage`** (block しない)。block 出力の開始後に失敗した場合と `systemMessage` 自体が書けない場合は **exit 1** (部分出力への追記はしない) |
| 時間予算 (12s) 超過 + 検出 0 件 (0.32.0) | **exit 0 + stderr `git_budget_exceeded` / `scan_incomplete` + `systemMessage`** (block しない)。「機密なし」の沈黙と区別できないため必ず見せる |
| 時間予算 (12s) 超過 + 検出 1 件以上 (0.32.0) | `decision: block` (従来どおり) + reason 冒頭に「一覧は不完全です」 |
| 時間予算 (12s) 超過 + 検出集合 ⊆ 同一 session で報告済みの集合 (0.32.0) | **exit 0 + stderr `scan_incomplete` + `systemMessage`** (block しない)。拾えたのは部分集合なので、黙ると「完走して新規なし」の沈黙と区別できない |

> 0.34.0 で `.npmrc` の内容ゲートを Stop にも適用した (Read と同じ判定を
> `hooks/_shared/npmrc.py` で共有する)。「意図的に管理対象とする」と承認する
> までもない設定専用の `.npmrc` で毎ターン block が出ていたのを止めるため。
> 判定できない事情 (読めない / decode 不能 / 64KiB 超 / symlink やディレクトリ)
> はすべて従来どおり報告する。追加の I/O は `.npmrc` 1 件あたり 1 回の
> lstat + read だけで、時間予算 (`budget.Deadline`) には計上していない
> (`.npmrc` は 1 repo に数個・通常 1KB 未満のため)。テスト:
> `hooks/check-sensitive-files/tests/test_checker.py::TestNpmrcContentGate`。
>
> 0.32.0 で hook 全体の時間予算 (12s、`budget.Deadline`) を導入した。hook timeout
> (15s) に到達すると Claude Code は hook を kill して**出力を discard** する
> (= 報告が 1 byte も出ない無音の fail-open) ため、少し手前で自分から打ち切って
> 「不完全だった」ことを見せる方に倒した。git 呼出 (1 回の上限は残予算と 10s の
> 小さい方) とパターン照合ループの両方が同じ締切を共有する。**block するか
> しないかの判定は変えていない** — 変わるのは打ち切りを言うか黙るかだけ。
>
> ただし **12〜15s かかっていた repo では報告件数が減る**: 予算導入前は完走して
> 全件出せていたのに、本版は 12s で打ち切る。15s に到達すれば報告が丸ごと消える
> (kill + discard) ので「部分報告 + 打ち切りの明示」を選んだトレードオフで、
> 打ち切りは必ず表示される (黙って減ることはない)。

> 0.31.0 で block reason に「**この block が次ターンから出なくなっても対処成功の
> 証拠ではない**」旨と確認コマンド (`git ls-files <path>`) の開示を足したが、
> **上表の判定は 1 行も変わっていない** (文面のみ)。沈黙は「同じ集合を報告済みか」
> だけで決まり、対処が有効だったかは見ていない — `.gitignore` の追記だけでは
> tracked は index に残るため、無効な対処の後の沈黙と成功後の沈黙が区別できな
> かった。根拠と代替案の棄却理由は
> [DESIGN.md](./DESIGN.md#session-単位の-once-only-0190) を参照。

> 0.33.0 で block reason の追記案内に**実行手段** (`Edit で追記`) を明記したが、
> **上表の判定は 1 行も変わっていない** (文面のみ)。`echo '.env' >> .gitignore`
> のようなシェルリダイレクト形は Bash 表の residual metachar 行どおり default /
> acceptEdits / dontAsk で **ask** に落ちるため、block した直後に「plugin が案内
> した手順を実行するのに plugin が承認を求める」2 段の摩擦になっていた。判定表を
> 変えずに、案内する手段を全 mode で allow される Edit / Write ツールへ寄せた
> (実測: `.gitignore` / `patterns.local.txt` への Edit / Write は機密パターンに
> 一致しないので全 mode allow)。

## `__main__` envelope 読み取り

| ケース | default | acceptEdits | auto | dontAsk | bypassPermissions |
|---|---|---|---|---|---|
| stdin が非 JSON / JSON だが dict でない / 読込例外 | **deny** + `stdin_parse_failed` | **deny** | **deny** | **deny** | **deny** |
| **stdin が 0 byte** (0.32.0 で新設) | **deny** + `stdin_empty` | **deny** | **deny** | **deny** | **deny** |

> 0.31.0 まで **0 byte stdin だけが `{}` を返し、各 handler が必須フィールド
> 欠如で allow に落ちていた** (stderr もログも無い無音 allow)。`__main__` 自身の
> 方針「envelope が読めないと bypass 判定もできない → 最厳 deny」と矛盾する
> 唯一の fail-open 分岐だったので、0.32.0 で他の読み取り失敗と同じ deny に
> 揃えた。ログ category (`stdin_empty`) は分けてあるので、ハーネスが正常系で
> 0 byte stdin を送る事態が起きた場合はログから切り分けられる。
>
> `ask_or_deny` (ask に倒す) を採らなかった理由: envelope が無いと
> `permission_mode` が読めず `ask_or_deny` は `make_ask` に落ちるが、
> Phase 0 実測のとおり **bypassPermissions 下では ask はそのままツール実行に
> 通る**ため、直そうとしている fail-open がその mode で残ってしまう。

## `__main__` catch-all (handler 内未捕捉例外)

| ケース | default | acceptEdits | auto | dontAsk | bypassPermissions |
|---|---|---|---|---|---|
| handler 内未捕捉例外 | ask | ask | ask | ask | **deny** |

**0.3.3 時点で `__main__` catch-all は未緩和**。tool 種別だけで一律 `ask_or_allow`
化すると fail-closed 境界が粗くなるため、0.3.4 以降で「特定の意図された例外
クラスのみ allow 緩和」として再設計予定。

## hook timeout (2 秒)

| ケース | 全 mode |
|---|---|
| hook timeout (2s) | **allow** (介在不能、Claude Code が続行) |

timeout だけ fail-open — hook プロセス自体が応答不能だと deny/ask を返せない。
**これは全 OS 共通**で、Unix 側にもこの fail-open を能動的に防ぐ内部タイムアウト
機構は無い (0.6.0 で SIGALRM ベースの soft-timeout を撤去済み)。

## プラットフォーム (0.34.0 で判定境界が変化)

| ケース | 全 mode |
|---|---|
| `signal.SIGALRM` が無い環境 (Windows 等) | **上記の各表どおり** (通常判定) |

0.33.x までは `__main__` 冒頭の `_is_unsupported_platform`
(`hasattr(signal, "SIGALRM")`) が、**機密と無関係な Read も含め全 tool 呼出を
deny** していた (インストール即無効化級の体験)。根拠だった内部 soft-timeout は
0.6.0 で撤去済みで本体は SIGALRM を使っておらず、outer timeout の fail-open は
全 OS 共通なので、「Windows だけ冒頭 deny」に対応する実際のリスク差は無かった。

撤去後の Windows は **未検証**であって**保護なし**ではない: 内部失敗は従来
どおり catch-all の `ask_or_deny` / `make_deny` に倒れ (`__main__` catch-all の
表)、`core/safepath.py` は `O_NOFOLLOW` / `O_CLOEXEC` が無い環境ではそのフラグを
落として `classify` の lstat 判定に依存する fallback を持つ。Windows CI
(`windows-latest` での両 suite 実行) は別チケット。テスト:
`tests/test_e2e.py::TestSigalrmlessPlatformUsesNormalPipeline` (実際に
`signal.SIGALRM` を取り除いて Read の通常判定を確認する。**Windows 実機の
検証ではない**)。
代わりに timeout を短く (2 秒) し発生頻度を抑える方針。
