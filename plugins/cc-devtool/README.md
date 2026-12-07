# cc-devtool

Claude Code の **marketplace と plugin を作る側**のための plugin です。marketplace / plugin のひな形の生成、
entry のレビュー、一括 validate と warning の読み方、manifest を編集したあとの自動 validate、`--plugin-dir` と
headless 起動での実機検証の手順、確かめた CLI の版つきの仕様リファレンスをまとめています。

hook・command・agent・skill・MCP の**部品ごとの書き方**は公式の `plugin-dev` plugin が扱います。cc-devtool は
**marketplace 側と検証**に絞っています。PR の前に version bump・CHANGELOG・テストの漏れを機械的に止めたいなら、
同じ marketplace の [`verify-plugin-release`](../verify-plugin-release/README.md) を使ってください (cc-devtool はその検査をしません)。

## インストール

```
/plugin marketplace add Mao-o/cc-mp-worktools
/plugin install cc-devtool@mao-worktools
```

## 入っているもの

### Skill

| Skill | 用途 |
|---|---|
| `scaffolding-plugins` | 新しい marketplace と、marketplace の中の plugin のひな形を作る (entry の追記込み) |
| `reviewing-marketplace-entries` | marketplace.json の entry と plugin.json を仕様に照らしてレビューする |
| `validating-plugins` | marketplace と plugin をまとめて validate し、warning / error の意味と直し方を示す |
| `managing-plugin-installs` | scope・install・uninstall・チームへの共有・auto-update・削除後の cache |
| `verifying-plugin-hooks` | `--plugin-dir` と headless 起動で hook の実発火を確かめる (`--permission-mode auto` と `< /dev/null` が必須) |
| `checking-plugin-manifest-spec` | manifest のキー・version の置き場所・予約名・validate の出力の読み方。各項目に確かめた CLI の版と根拠を付けた仕様リファレンス |

plugin は `rules/` を配れないため、仕様リファレンスは skill の `references/` に置いています。

### スクリプト (`scripts/`)

どれも Python 3.11 以上の標準ライブラリだけで動きます (`jq` は使いません)。対象の marketplace root は引数で
受け、既定は cwd です。

| スクリプト | 用途 |
|---|---|
| `new_marketplace.py <dir> --owner <名前> --description <説明>` | marketplace のひな形 (`--plugin` で最初の plugin も) |
| `new_plugin.py <名前> --description <説明> [--root <dir>] [--type skill\|agent\|hook\|command\|mcp]` | plugin のひな形と entry の追記。version は plugin.json にだけ書く |
| `validate_all.py [--root <dir>] [--strict]` | marketplace と、entry が指す plugin をまとめて validate する |
| `list_plugins.py [--root <dir>] [--json]` | entry と plugin.json の要点の一覧。食い違いを `!` で示す |
| `probe_cli_spec.py [--json]` | 試験用の marketplace を一時ディレクトリに作って validate にかけ、キーの受理・未知のキーの扱い・version の二重指定・予約名の扱いを出す |

skill からは `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/<名前>.py"` で呼びます。

名前の検査 (kebab-case と予約名) は、marketplace 名は公式 docs の一覧、plugin 名は validate が error / warning に
すると実測 (CLI 2.1.337) で確かめた規則だけを見ます。plugin 名はハイフンを除いた形でも照合します (`claudecode` / `clau-de` など)。網羅ではありません。最後は `claude plugin validate` の結果に任せてください。

ひな形の生成は `--root` (marketplace を作るときは作るディレクトリ) の外に書きません。何かに触る前に、書き込み先を
すべて実体のパス (symlink と `..` を解決した先) にし、以降はそのパスだけを使います。実体が `--root` の外になるとき
(`metadata.pluginRoot` の `..`・絶対パス、外を指す `plugins/` の symlink、外を指す `.claude-plugin/marketplace.json` や
`.claude-plugin/` の symlink) は、何も作らず何も書かずに止まります (`..` や絶対パスでも、実体が root の内側ならそこに
作ります。root の内側を指す symlink は、リンク先を更新します)。entry の `source` は、CLI が名前だけの `source` を解決する
`metadata.pluginRoot` (`..`・`.`・空の段・絶対パス・バックスラッシュを含まない相対パス、または未指定) では従来どおり、
それ以外の pluginRoot では、実体の置き場所への root からの相対パス (`./plugins/<名前>` の形) を書きます

- 既に在る plugin のディレクトリやファイルには上書きしません (「既に在る」で止まります)。書き換えるのは
  marketplace.json だけです
- 途中で書き込みに失敗したときは、その実行が作ったファイルとディレクトリだけを消して exit 1 で止まります。
  前から在ったディレクトリは消しません
- marketplace を作るとき、作るディレクトリの親は作りません (無ければ止まります)

### Hook (PostToolUse `Write|Edit`)

`.claude-plugin/marketplace.json` か `.claude-plugin/plugin.json` を Write / Edit したあとに、その `.claude-plugin/` の
親ディレクトリを `claude plugin validate` にかけます。

- error / warning があるときだけ、validate の出力を `additionalContext` で Claude に伝えます。**block はしません**
- 成功したときは何も出しません。`claude` が無い・20 秒で終わらない・想定外の例外のときも、何も出さずに通します
- validate が毎回出す「Plugin directory checks ...」の塊 (README・LICENSE・icon など、公式の plugin directory への
  提出向けの検査。終了コードを変えない) は落とします
- 対象のパスは argv で渡します (shell を通しません)
- **manifest を編集するたびに `claude plugin validate` を自動で起動します。** この validate は
  `DISABLE_TELEMETRY=1` と `CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=1` を足した環境で起動します (ほかの環境変数は
  そのまま引き継ぎます)。この 2 つで、観測した範囲では外への接続は 0 件でした (下の「外部送信」)。validate を
  自動で走らせたくないときは plugin を無効にしてください

## 仕様の記述は古くなります

仕様リファレンスの記述は、確かめた時点 (CLI 2.1.332 / 2.1.333、2026-12-01。項目ごとに版を書いています) のものです。

- 食い違ったら `claude plugin validate` の結果を信じてください
- validate が何も言わないことは、その設定が効く根拠になりません (未知のキーも load 時に無視されるだけです)
- 予約名は validate が網羅しません
- CLI を上げたら `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/probe_cli_spec.py"` を走らせ、`checking-plugin-manifest-spec`
  の `references/validate-behavior.md` の表と比べてください

## 外部送信

plugin 自身のコードは何も送りません。外へ接続しうるのは、plugin が起動する `claude plugin validate` です。

- **hook が自動で走らせる validate** は、`DISABLE_TELEMETRY=1` と `CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=1` を
  付けて起動します。2026-12-01・CLI 2.1.333 の観測では接続は 0 件でした
- **利用者が手で打つ validate と、同梱スクリプト (`validate_all.py` / `probe_cli_spec.py`) が起動する validate** は、
  利用者の環境のまま動きます。既定の設定では外へ接続します (下の表)。止めたいときは、利用者の環境に上の
  どちらかの変数を設定してください

観測の範囲 (2026-12-01、CLI 2.1.333、macOS): HTTPS のプロキシを、外へ転送しない手元の待ち受け (接続先を記録して
切るだけ) に向けて、validate を 3 回ずつ走らせました。

| 設定 | 接続 |
|---|---|
| 既定の設定 | 3 回とも、`api.anthropic.com:443` と `http-intake.logs.us5.datadoghq.com:443` (ログの受け口) に 1 回ずつ |
| `DISABLE_TELEMETRY=1` | 0 件 |
| `CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=1` | 0 件 |
| hook が起動した validate (2 つの変数つき。error / warning / 成功の manifest を 1 回ずつ) | 0 件 (同じ観測で、変数を付けない版の hook は `api.anthropic.com:443` とログの受け口に 3 回ずつ接続した) |

- 送っている中身は確かめていません (TLS のため)
- 2 つの変数を付けても付けなくても、validate の出力と exit code は同じでした (成功・warning・error の manifest で比較)。
  接続を拒否しても、validate の結果 (exit code) は変わりませんでした
- 接続の有無は CLI の版と、利用者の設定や環境変数で変わりえます。上の表は観測した範囲の結果です

ひな形の生成 (`new_marketplace.py` / `new_plugin.py`) は外へ接続しません。書くのは `--root` (または作るディレクトリ)
の中だけで、`probe_cli_spec.py` が書くのは自分で作った一時ディレクトリの中だけです (終わったら消します)。

## 要件

- Python 3.11 以上 (`python3` が PATH にあること)
- Claude Code CLI (`claude plugin validate` を使うもの)
- macOS と Linux で確かめています。Windows は対象外です

## テスト

```bash
cd plugins/cc-devtool/scripts && python3 -m unittest discover tests
cd plugins/cc-devtool/hooks/validate-manifest && python3 -m unittest discover tests
```

`claude` は偽物に差し替えて動かすので、CLI が無くても走ります。
