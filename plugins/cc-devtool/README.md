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
すると実測で確かめた規則だけを見ます。網羅ではありません。最後は `claude plugin validate` の結果に任せてください。

ひな形の生成は `--root` (marketplace を作るときは作るディレクトリ) の外に書きません。`metadata.pluginRoot` の `..`・
絶対パスや、外を指す symlink で置き場所が外になるときは何も作らずに止まります。途中で書き込みに失敗したときは、
作りかけを消して exit 1 で止まります。

### Hook (PostToolUse `Write|Edit`)

`.claude-plugin/marketplace.json` か `.claude-plugin/plugin.json` を Write / Edit したあとに、その `.claude-plugin/` の
親ディレクトリを `claude plugin validate` にかけます。

- error / warning があるときだけ、validate の出力を `additionalContext` で Claude に伝えます。**block はしません**
- 成功したときは何も出しません。`claude` が無い・20 秒で終わらない・想定外の例外のときも、何も出さずに通します
- validate が毎回出す「Plugin directory checks ...」の塊 (README・LICENSE・icon など、公式の plugin directory への
  提出向けの検査。終了コードを変えない) は落とします
- 対象のパスは argv で渡します (shell を通しません)

## 仕様の記述は古くなります

仕様リファレンスの記述は、確かめた時点 (CLI 2.1.332、2026-12-01) のものです。

- 食い違ったら `claude plugin validate` の結果を信じてください
- validate が何も言わないことは、その設定が効く根拠になりません (未知のキーも load 時に無視されるだけです)
- 予約名は validate が網羅しません
- CLI を上げたら `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/probe_cli_spec.py"` を走らせ、`checking-plugin-manifest-spec`
  の `references/validate-behavior.md` の表と比べてください

## 外部送信

plugin 自身のコードは何も送りません。ただし hook と `validate_all.py` / `probe_cli_spec.py` が起動する
`claude plugin validate` は、実行のたびに外へ接続します。CLI 2.1.333 で、HTTPS のプロキシを手元の待ち受けに向けて
観測したところ、1 回の validate ごとに `api.anthropic.com:443` と `http-intake.logs.us5.datadoghq.com:443` (ログの
受け口) への接続がありました。暗号化されているので中身は見ていません。接続を拒否しても validate の結果は変わりませんでした。

ひな形の生成 (`new_marketplace.py` / `new_plugin.py`) は外へ接続しません。書くのは指定したディレクトリの中だけで、
`probe_cli_spec.py` が書くのは一時ディレクトリの中だけです (終わったら消します)。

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
