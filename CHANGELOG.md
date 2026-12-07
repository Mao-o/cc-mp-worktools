# Changelog (marketplace)

このファイルは **marketplace 全体**の変更履歴です。記録するのは次の 4 種だけです:

- plugin entry の**追加 / rename / 削除** (`.claude-plugin/marketplace.json`)
- **root ドキュメント**の方針変更 (README / CLAUDE.md / SECURITY.md / CONTRIBUTING.md)
- **CI / 共通スクリプト**の変更 (`.github/workflows/` / `scripts/` / `Makefile`)
- **repo 衛生**の変更 (`.gitignore` / LICENSE / repo 同梱の設定ファイル)

個々の plugin の機能変更・修正は**各 plugin の `CHANGELOG.md`** に書き、ここには
書きません (`plugins/<name>/CHANGELOG.md`)。plugin を 1 つ直すたびに 2 ファイルを
更新する運用は破綻するためです。

見出しは **日付 (`## YYYY-MM-DD`)** です。marketplace 自体はバージョン番号を持たず
(更新判定のキーは各 plugin の `plugin.json` の `version`)、semver を振ると
「plugin のバージョン」と混同されるため採っていません。

## 2026-12-07

### Changed

- `scripts/check_skill_allowed_tools.py` の frontmatter の切り出しを、Claude Code の読み方 (CLI 2.1.337 の `claude plugin validate` の実測。skill の読み込みも同じ正規表現を使う) に揃えた。
  先頭の `---` から最初に現れる `---` までを frontmatter とし、その `---` が単独の行でない形 (`---x`・`----`・`--- x`・値の途中の `---`) は、
  以前は丸ごと skip されて `allowed-tools` が素通りしていたので、読んだうえでずれとして FAIL にする。
  開きの `---` の後ろの空白は JavaScript の `\s` に合わせ (U+FEFF も空白として読む)、先頭の BOM は 1 つだけ落とす
- 開きの `---` の後ろに `---` が 1 つも無い SKILL.md (`...` で終えて本文にも `---` が無い形・閉じ無し) は、skip せずに FAIL にする。
  Claude Code は frontmatter として読まないので、name も description も `allowed-tools` も効かない壊れた skill になる。
  `...` は閉じにならず、本文のどこかに `---` (水平線など) があれば Claude Code はそこまでを frontmatter として読むので、検査も同じ範囲を読む。
  閉じの候補が無い入力では照合の前に判定し、長い入力で照合が二乗の時間になるのを避ける
- 行頭に空白がある ` ---` は、Claude Code と同じく開きと読まない (以前は開きと読んでいた)。
  現在の SKILL.md 20 件はすべて通る
- 同じ検査で、検査が読めない形の frontmatter を `allowed-tools` の有無に関係なく FAIL にする。
  検査が読めるのは、空行・コメント・字下げなしの `key: value` の行 (key は語か、それを引用符で囲んだもの)・最初の key の後ろの字下げした行・字下げなしの `- ` の行・閉じ括弧 (`]`・`}`) だけの行でできた frontmatter。
  全部の key を字下げした形 (タブも)・flow mapping `{...}`・エスケープした key (`"allowed\x2dtools"`)・merge key `<<` の `allowed-tools` は、
  Claude Code (CLI 2.1.337 の `claude plugin validate` の実測) が読むのに、以前の検査は読まずに PASS にしていた。
  `...` の行と、語でない key (`x.y` など) も読める形に入れない。現在の SKILL.md 20 件はすべて通る
- 同じ検査で、frontmatter に改行でない行区切り (VT・FF・U+001C〜U+001E・U+0085・U+2028・U+2029) があれば FAIL にする。
  Python は行を分けるが YAML は分けないので、`# x<U+2028>name: s` の後ろに字下げした `allowed-tools` を書くと、
  Claude Code (CLI 2.1.335〜2.1.337 の validate の実測) はトップレベルの key と読むのに、検査は値の続きとして PASS にしていた
- 同じ検査で、公式の frontmatter のフィールド `disallowed-tools:` (key を引用符で囲んだ形も) を書いた SKILL.md を、`allowed-tools` のキーとして読めない行として FAIL にしていたのを直した (旧版からある止めすぎ)。
  キーとして読めない行の保険が `allowed-tools` の語を部分一致で探していたので、`disallowed-tools` にも当たっていた。
  語の前に文字・数字・`_`・`-` が付いた `allowed-tools` は別のフィールドとして読み、`disallowed-tools` の値は検査しない (この検査の対象は `allowed-tools` の Bash の付与)。
  `allowed-tools` のキーとして読めない形 (`? allowed-tools` など) は、これまでどおり FAIL にする。現在の SKILL.md 20 件はすべて通る

## 2026-12-01

### Added

- plugin `cc-devtool` を追加した (marketplace entry、README の Plugins / Privacy / Codex の表、SECURITY.md の前提)。
  marketplace / plugin のひな形生成・entry のレビュー・一括 validate・manifest 編集後の自動 validate・実機検証の手順と、
  CLI の版つきの仕様リファレンスをまとめる
- plugin `autonomous-dev` を追加した (marketplace entry、README の Plugins / Privacy / Codex の表)。無人で回す開発の設計と準備の
  Skill 集で、`designing-autonomous-loops` と `improving-relentlessly` を同梱する。hook は無い

## 2026-11-28

### Added

- 時間を測るテスト (入力を大きくして処理が線形か・制限時間内に終わるかを確かめるもの) の共通の
  切り替え `RUN_TIMING_TESTS` を足した。1 のときだけ走らせる前提で、`scripts/test-all.sh` は
  既定で 1 を立てて表示し (外から 0 を渡したときだけ飛ばす。ほかの値は 1 に揃える)、CI の Windows の job も 1 を立てる。
  README の Development と CONTRIBUTING の検証に説明を足した。plugin のテストはまだ切り替えを読まないので、結果は変わらない
- CI の `tests-windows` に cloud-account-guard の `tests.test_windows_config_dir` の 1 モジュールだけを
  足した (Windows の設定 dir の決め方。suite 全体は FIFO などで Windows に未対応なので流さない)。
  matrix の各 entry に実行の対象 (`target`) を持たせた

## 2026-11-25

### Changed

- リリース tag の規約 (CLAUDE.md / README / CONTRIBUTING) に例外を足した。1 回の push に
  同じ plugin の bump が複数入ったときの途中の版の tag は、push する側が push のときに、
  その版が main に入った commit へ CI と同じ書式の annotated tag で打つ (版と tag を 1:1 に
  保つため。その commit は CI を個別には通っていない)。「手で打たない」と「判定・作成ロジックの
  一本化」は push 時点の版についての記述だと読めるように揃えた
- `scripts/check_skill_allowed_tools.py` の ALLOWLIST のコメントを言い換えた (挙動の変更なし)

## 2026-11-24

### Added

- plugin `humanq` を追加した (marketplace entry、README の Plugins / Privacy / Codex の表、
  SECURITY.md の脅威モデルの前提)。bd の判断待ちを localhost の画面に出し、回答を bd に書き戻す

## 2026-11-17

### Changed

- README の Privacy 表の `llms-docs` の行を、skill の区別ではなく取得の種類で書き直した
  (skill の再編で「専用の 3 skill」という区別が無くなっていた)。同梱 presets の取得先、
  `body: fetch` の preset が `llms.txt` に並べる各ページ、`respect_robots` の preset の
  `robots.txt`、利用者が `sources.json` に書いた URL。送るヘッダと無効化の列は実装と照合して変更なし

## 2026-11-03

### Changed

- `scripts/check_skill_allowed_tools.py` の ALLOWLIST で、llms-docs の Bash 単独の許可を
  skill 4 件の SKILL.md パスから `plugins/llms-docs/skills/` 配下の指定に変えた
  (llms-docs の skill は引数が質問ごとに変わるスクリプトを打つので、完全一致に絞れない)。
  skill を足す・消すときに ALLOWLIST の変更が要らず、plugin と root を別々の変更で
  直しても検査が通る。`Bash(... *)` と他の plugin の skill は従来どおり FAIL、
  配下に Bash 単独を持つ skill が 1 つも無ければ「実体の無い許可リスト」として FAIL。
  symlink で実体が範囲の外にある SKILL.md には許可を効かせない。
  codex-pr-review の許可は skill 単位のまま

## 2026-11-01

### Added

- CI に **skill の `allowed-tools` 検査**を追加 (`scripts/check_skill_allowed_tools.py`、
  `.github/workflows/validate.yml` の `validate` job)。`plugins/*/skills/*/SKILL.md` の
  Bash の付与は完全一致の形だけを許し、`Bash(... *)` と `Bash` 単独を FAIL にする
  (`allowed-tools` は制限ではなく「確認なしで使える」付与なので、`*` があると
  読み取り専用のつもりの付与が書き込み系まで通る)。検査導入前から Bash 単独を
  付けていた 5 skill (llms-docs の 4 skill と codex-pr-review の 1 skill) は
  script の ALLOWLIST に置き、絞り終えたら外す (対応する付与が無い許可リストは
  FAIL)。script のテストは `scripts/tests/` に置き、同じ job で実行する
- 同じ検査は、frontmatter を読めない形を黙って通さず FAIL にする (fail closed)。
  行末・列 0 のコメント、複数行の flow list、引用符付きの scalar、キーの別表記
  (`allowed-tools :` / `"allowed-tools":`)、先頭の BOM、付与の末尾空白を読み、
  付与の形に合わない項目・括弧の中の ` #` (YAML ではコメントになる)・キーの重複・
  キーとして読めない `allowed-tools` の行・閉じていない flow list・値に `Bash` が
  あるのに Bash の付与を読み取れない場合を FAIL にする。既定の root で検査したときは、
  許可リストにある skill の rename・削除も FAIL にする
- `make validate` に同じ検査と `scripts/tests/` のテストを足し、`CONTRIBUTING.md` の
  検査の表に載せた

### Changed

- `llms-docs-canary.yml` のコメントを現状に合わせた (削除済みの旧 script を
  「削除予定の互換 shim」と書いたままだった。挙動の変更なし)

## 2026-10-13

### Changed

- plugin `verify-cloud-account` を **`cloud-account-guard` に rename** (0.23.0)。
  `.claude-plugin/marketplace.json` の entry (name / displayName / source) を差し替え、
  README の plugin 一覧・"Renamed / removed plugins" 節 (設定パスと環境変数の移し方) と
  SECURITY.md の節名を更新。利用者がいないため、旧名 entry を 1 リリース残す手順は省略した。
  CLAUDE.md の旧規約 tag の説明 (`v0.3.2`) には現在の名前を併記

## 2026-09-23

### Added

- CI に **Windows 探索用 job** を追加 (`.github/workflows/validate.yml` の
  `tests-windows`)。sensitive-files-guardrail の 2 suite
  (`check-sensitive-files` / `redact-sensitive-reads`) を `windows-latest` /
  Python 3.12 の matrix で回す。0.34.0 で「SIGALRM が無い環境では全 tool 呼出を
  deny」という実質 Windows 無効化ゲートを撤去したが、CI は ubuntu-latest のみで
  未検証だったのが動機。**当面は赤である前提の調査用**なので
  `if: github.event_name == 'workflow_dispatch'` で手動起動に限定し、
  pull_request / push のゲートには載せない。`continue-on-error` は付けず
  (赤を隠さない)、`tag-plugin-releases` の `needs` にも入れない。
  Windows が安定して green になったら `tests` job の matrix へ統合して畳む。

### Changed

- **`tests-windows` を PR / push のゲートに昇格**。sensitive-files-guardrail
  0.34.1 (encoding を UTF-8 固定) / 0.34.2 (posix 前提の解消) で両 suite が
  windows-latest で green になったため、`if` を `workflow_dispatch` 限定から
  `schedule` 以外 (= PR / push / 手動) に広げ、`tag-plugin-releases` の `needs` にも
  加えた (Windows で赤の commit に SFG の version を指す tag を残さない)。
  `tests` job の matrix へは統合しない — あちらは `scripts/test-all.sh` で全 plugin を
  列挙する作りで、SFG 以外の plugin の Windows 対応は未着手のため
  README の CI 説明 (「手動起動限定・PR ゲート外」) も更新
- `.gitignore` に `.beads.gate.lock` を追加。bd の merge-slot gate が作る実行時の
  ロックファイルで、`.beads/` の外 (repo root) に置かれるため既存の ignore に
  掛かっていなかった

## 2026-09-19

このファイルの開始時点。以降の marketplace レベルの変更をここに追記していきます。

### Added

- root に `CHANGELOG.md` (このファイル) / `SECURITY.md` / `CONTRIBUTING.md` を新設。
- README に「Privacy & data flow」表 (plugin ごとの外部送信の有無・送信先・送る内容・
  無効化方法) を追加。
- 各 plugin entry に `displayName` を設定 (UI 表示名)。
- marketplace entry と `plugin.json` の `description` / `keywords` の同期を検証する
  `scripts/check_marketplace_entry_sync.py` を追加し、CI と `make validate` に組み込み。
- sensitive-files-guardrail の repo 同梱パターン tier
  (`.claude/sensitive-files-guardrail/patterns.txt`) を commit 対象にし、テスト
  fixture のダミー鍵をこのリポジトリ全体で除外対象として共有。
- **リリース tag 規約を `<plugin-name>/v<version>` に定めた** (例
  `sensitive-files-guardrail/v0.33.1`)。`plugin.json` の `version` と 1:1 に対応する。
  main への push で CI が対応する tag を annotated tag として自動作成・push する
  (`.github/workflows/validate.yml` の `tag-plugin-releases` job。validate / lint /
  tests が green のときだけ、既存 tag は打ち替えない)。判定・作成ロジックは
  `scripts/backfill-plugin-tags.sh` に一本化 (既定 dry-run / `--apply` で実行)。
  2026-06-13 以降のリリースが未 tag のまま積み上がり、`git tag --contains` で
  出荷の有無を追えなくなっていたのが動機。
- CI に **`ruff check`** の job を追加 (root `pyproject.toml` の `[tool.ruff]`、
  規則は E / F / W、`target-version = "py311"`、行長 E501 は無視)。CI は ruff の
  version を固定する。ローカルは `make lint`。
- unit test の CI 実行を **Python 3.11 / 3.12 / 3.13 の matrix** に拡張し、
  `validate` job から独立した `tests` job に分離した (`fail-fast: false`)。
- `Makefile` に `lint` target を追加 (`RUFF` 変数で実行系を差し替え可能)。
- `CONTRIBUTING.md` に「lint / 型チェック」節と「`claude plugin eval` について」節、
  「リリース tag」節を追加。`README.md` / `CLAUDE.md` にもリリース tag 規約を記載。

### Changed

- **型チェッカ (mypy / pyright) は導入しないことを決めた** — 理由は
  `CONTRIBUTING.md` の「lint / 型チェック」節に記録。
- **`claude plugin eval` は CI に導入しないことを決めた** — 認証必須 + 実モデル
  呼び出しによる課金、fork PR で動かない secret 依存、要求 CLI version が固定版より
  新しい点が折り合わないため。理由は `CONTRIBUTING.md` に記録。
- `.github/workflows/validate.yml` に top-level `permissions: contents: read` を設定し、
  書き込みは `tag-plugin-releases` job に限定した。
- `validate` job の Python バージョン固定理由のコメントを実態に合わせた。従来は
  「各 plugin の unittest が tomllib (3.11+) を使うため」と書いていたが、tomllib を
  使うのは sensitive-files-guardrail の 1 モジュールの **optional import** だけで
  (未搭載時は「未対応」扱い、テストも skip する)、下限を決めているのは repo の
  宣言方針 (Python 3.11+) だった。
- `.gitignore` / `make clean` に `.ruff_cache` を追加。
- 旧規約の bare tag (`v0.2.0` 〜 `v0.14.0`) は残すが今後は打たない方針を明記した
  (marketplace 全体を指すものと個別 plugin を指すものが名前から区別できず混在して
  いた)。
- entry 側の `description` / `keywords` を各 `plugin.json` の値に揃えた
  (`plugin.json` を single source of truth として扱う)。
- README / CLAUDE.md の ref 固定の説明を修正。到達不能な tag を例示していたのをやめ、
  `@<ref>` が固定するのは **marketplace の checkout** であり plugin のバージョンとは
  独立であることを明記。

### 開始時点の plugin バージョン

| Plugin | Version |
|---|---|
| `external-ai-assist` | 0.11.0 |
| `file-split-advisor` | 0.5.0 |
| `llms-docs` | 0.24.1 |
| `sensitive-files-guardrail` | 0.33.1 |
| `session-facts` | 0.12.0 |
| `verify-cloud-account` | 0.15.0 |

これ以前の履歴は各 plugin の `CHANGELOG.md` を参照してください。
