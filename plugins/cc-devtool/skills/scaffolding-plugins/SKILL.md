---
name: scaffolding-plugins
description: |
  Claude Code の marketplace と plugin のひな形を、同梱スクリプトで生成する手順。新しい marketplace
  (marketplace.json・README・.gitignore) を作る場合と、既存の marketplace に plugin (plugin.json・README・CHANGELOG・
  skill / agent / hook / command / MCP の最小の部品) を作って marketplace.json に entry を足す場合の両方を扱う。
  名前の kebab-case と予約名を生成前に検査し、version は plugin.json にだけ書く。
  Use when: 新しい marketplace を作る、marketplace に plugin を追加する、plugin のひな形がほしい。
  Triggers: marketplace を作る, marketplace を追加, 新しい plugin, plugin を追加, plugin のひな形, scaffold,
  create marketplace, create plugin, new plugin, プラグインを作る, マーケットプレイスを作る
---

# marketplace と plugin のひな形を作る

同梱の 2 本のスクリプトで生成する。どちらも Python 3.11 以上の標準ライブラリだけで動き、対象のディレクトリを
引数で受ける (cwd に依存しない)。

| スクリプト | 作るもの |
|---|---|
| `new_marketplace.py` | 新しい marketplace (`.claude-plugin/marketplace.json` / `README.md` / `.gitignore` / `plugins/`) |
| `new_plugin.py` | 既存の marketplace の中の plugin と、marketplace.json の entry |

## 先に決めること

利用者に聞いて決める (引数で渡されていれば聞かない):

- **marketplace を作るとき**: 作る場所、marketplace 名 (kebab-case。既定は作るディレクトリの名前)、
  owner の名前 (と任意で email)、marketplace の説明、最初の plugin を作るか
- **plugin を作るとき**: plugin 名 (kebab-case)、対象の marketplace root、説明、部品の種類
  (`skill` / `agent` / `hook` / `command` / `mcp`)、必要なら license (SPDX)・category・keywords

名前の注意:

- marketplace 名には予約名がある。スクリプトは公式 docs の一覧と `claudeai-` 始まりを弾くが、
  公式の偽装と見なせる名前や別綴りまでは見ない。`claude plugin validate` も予約名を網羅しない
- plugin 名は、Anthropic 自身の plugin と見間違える名前が validate で指摘される。`claude-` / `cc-plugin-` などで
  始まる名前は error、`claude` / `anthropic` / `anthropics` がハイフンで区切った語としてどこかに入る名前
  (`my-claude-notes` など) は warning。スクリプトはどちらも作らない (warning を 0 に保つため)。検査は実測 (CLI 2.1.337) で確かめた
  規則だけで、ハイフンを除いた形 (`claudecode` / `clau-de` など) も見る。網羅ではないので、最後は validate の結果に任せる
- 規則の根拠と確認した版は checking-plugin-manifest-spec skill の references (`marketplace-schema.md` の
  「名前の予約」) にある

## marketplace を作る

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/new_marketplace.py" <作るディレクトリ> \
  --owner "<owner の名前>" --description "<marketplace の説明>" \
  [--name <marketplace 名>] [--email <addr>] \
  [--plugin <最初の plugin 名> --type <skill|agent|hook|command|mcp> --plugin-description "<説明>"]
```

- 説明は `metadata.description` に書く (現行の docs は top-level `description` を主に載せるが、`metadata` 下は
  後方互換で受理され、top-level を受理しない古い CLI でも通る)
- `--plugin` を渡すと `new_plugin.py` と同じ手順で最初の plugin も作る。plugin を作れなかったら marketplace ごと消して止まる
- plugin が 0 個の marketplace には、validate が `Marketplace has no plugins defined` の warning を出す。warning を
  0 にしたいなら `--plugin` で最初の plugin も作る
- 書き込むのは `<作るディレクトリ>` の中だけ。親ディレクトリは作らない (無ければ止まる)。途中で失敗したら、
  その実行が作ったものだけを消して exit 1 で止まる
- git の初期化はしない。必要なら利用者に確かめてから `git init` する

## plugin を追加する

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/new_plugin.py" <plugin 名> --root <marketplace root> \
  --description "<説明>" --type <skill|agent|hook|command|mcp> \
  [--author <名前>] [--license MIT] [--category <名前>] [--keyword <語> ...]
```

- `--root` の既定は cwd。root に `.claude-plugin/marketplace.json` が要る
- 置き場所は `<root>/plugins/<名前>`。marketplace.json に `metadata.pluginRoot` があれば、その下に置き、entry の
  `source` は、名前だけの source を CLI が解決する pluginRoot (`..`・`.`・空の段・絶対パス・バックスラッシュを含まない相対パス) なら
  名前だけ、それ以外 (`./x/../plugins`・root の内側を指す絶対パスなど) なら実体の置き場所への `./` 始まりの相対パスにする。書き込み先の実体が `--root` の外になる (`pluginRoot` の `..`・絶対パス、外を指す
  `plugins/` の symlink、外を指す `.claude-plugin/marketplace.json` や `.claude-plugin/` の symlink) なら、何も作らず
  何も書かずに止まる。root の内側を指す symlink はリンク先を更新する
- 書き込み先は、何かに触る前に実体のパス (symlink と `..` を解決した先) にしてから使う。plugin のディレクトリが
  既に在れば止まり、既存のファイルには上書きしない
- 途中で書き込みに失敗したら、その実行が作ったファイルとディレクトリだけを消して exit 1 で止まる。前から在った
  ディレクトリは消さない (marketplace.json は変わらない)
- `version` は plugin.json にだけ `0.1.0` を書く。entry には書かない (理由は checking-plugin-manifest-spec skill の
  `version-placement.md`)
- `description` / `keywords` は plugin.json と entry の両方に同じ値を書く (install 前の一覧は entry の値を表示する)
- `author` の既定は marketplace.json の `owner.name`
- marketplace.json は字下げ 2 の JSON に書き直す (キーの順序は保つ)。元の書式 (1 行の配列など) は崩れるので、
  差分が大きくなることを利用者に伝える
- entry を足したくないときは `--skip-marketplace-update`

部品ごとに生成するもの:

| `--type` | 生成するファイル | 次に書くこと |
|---|---|---|
| `skill` | `skills/<名前>/SKILL.md` | description に「何をするか」と「どんなときに使うか」を書く |
| `agent` | `agents/<名前>.md` | 役割と `tools` を絞る |
| `hook` | `hooks/hooks.json` (PreToolUse / Bash) + `hooks/example.py` | matcher と判定を書く。自分の plugin のファイルは `${CLAUDE_PLUGIN_ROOT}` で指す |
| `command` | `commands/<名前>.md` | コマンドの本文を書く |
| `mcp` | `.mcp.json` | `command` / `args` を実在の MCP サーバーに書き換える |

どの型でも `README.md` (install の行つき) と `CHANGELOG.md` を作る。

## 作ったあと

1. 生成物の TODO を埋める
2. `claude plugin validate <plugin のディレクトリ>` と、marketplace root で `claude plugin validate .` を走らせる。
   まとめて走らせるなら validating-plugins skill。cc-devtool の hook が入っていれば、manifest を編集するたびに
   自動で validate し、error / warning のときだけ知らせる
3. entry の中身を確かめるなら reviewing-marketplace-entries skill
4. hook を持つ plugin は、validate が通っても発火するとは限らない。verifying-plugin-hooks skill の手順で実機で確かめる

## 守ること

- plugin root の外を相対パスで指さない (install 時に cache へコピーされ、外への参照は壊れる)
- plugin root に `rules/` や `CLAUDE.md` を置いても読まれない。常に効かせたい指示は skill か hook にする
- 生成に失敗したら、スクリプトの `ERROR:` の行をそのまま利用者に見せる
