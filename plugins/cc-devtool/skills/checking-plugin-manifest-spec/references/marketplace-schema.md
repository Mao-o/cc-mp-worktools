# marketplace.json / plugin.json のキーと名前の規則

各項目に、確かめた CLI の版・日付・根拠の種類を付けている。

- **実測**: `claude plugin validate` に試験用の manifest をかけて確かめた
- **docs のみ**: 公式 docs に書いてあるだけで、CLI では確かめていない

ここに書いた内容は CLI が上がると古くなる。手元の CLI と食い違ったら、`claude plugin validate` の
結果を信じる。確かめ直すには `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/probe_cli_spec.py"` を使う
(使い方は同じディレクトリの `validate-behavior.md`)。

目次: marketplace.json の top-level / plugin entry (`plugins[]`) / source の形 / plugin.json /
名前の予約 (marketplace 名・plugin 名)

公式 docs の現行ページ (2026-12-01 時点):

- https://code.claude.com/docs/en/plugins/marketplace-reference
- https://code.claude.com/docs/en/plugins/manifest-reference
- https://code.claude.com/docs/en/plugins/loading
- https://code.claude.com/docs/en/plugins/components
- https://code.claude.com/docs/en/plugins/cli-reference
- https://code.claude.com/docs/en/plugins/troubleshooting

## marketplace.json の top-level

確認: docs 2026-12-01 / CLI 2.1.332。

| キー | 必須 | 内容 | 根拠 |
|---|---|---|---|
| `name` | ○ | marketplace 名 (kebab-case)。利用者に見える。同名の marketplace を 2 回登録すると後勝ち (置き換え) | docs |
| `owner` | ○ | `name` が必須、`email` / `url` は任意 | 実測 (`owner.url` も warning なし) |
| `plugins` | ○ | entry の配列 | 実測 |
| `description` | 事実上必須 | top-level か `metadata.description` のどちらかに書く。どちらにも無いと warning | 実測 |
| `version` | | marketplace manifest の版。`metadata.version` でも受理される | 実測 |
| `$schema` | | editor の補完用。Claude Code は load 時に無視する。公式の schema URL は無い (404) | 実測 (受理)。404 は 2026-06-13 の確認 |
| `metadata.pluginRoot` | | 相対 source の接頭辞 (`"./plugins"` にすると `"source": "formatter"` と書ける)。marketplace の外 (`../x` など) を指すと、名前だけの `source` が `must be a relative path inside the marketplace` の error になる。`..` を含む (`./x/../plugins`)・絶対パス・空の段 (`a//b`)・`.` の段 (`./a/./b`) の pluginRoot も、名前だけの `source` は `Bare source name ... cannot resolve` の error になる。`./` で始まる `source` は pluginRoot に関係なく root から解決される | docs。外を指す場合と、`..` などを含む場合は実測 (2.1.332 / 2.1.333 / 2.1.337) |
| `allowCrossMarketplaceDependenciesOn` | | 依存を許す別の marketplace の一覧。載っていない marketplace への依存は install 時に止まる | 実測 (受理のみ) |
| `forceRemoveDeletedPlugins` | | `plugins` から消した plugin を利用者側でもアンインストールする | 実測 (受理のみ) |
| `renames` | | 旧 plugin 名から現行名への対応。削除した plugin は `null` | 実測 (受理のみ) |

- top-level の `description` / `version` は CLI 2.1.101 では `Unrecognized keys` の error だった。
  2.1.175 から受理される。古い CLI の利用者も相手にするなら、`metadata.description` に書くほうが安全
  (`metadata` 下は現行も後方互換で受理)
- 未知の top-level キーは error ではなく warning (`Unknown field '...'. Claude Code ignores it at load time.`)。
  load 時は無視される (2.1.332 実測)

## plugin entry (`plugins[]`)

確認: docs 2026-12-01 / CLI 2.1.332。

| キー | 内容 | 根拠 |
|---|---|---|
| `name` (必須) | kebab-case。marketplace 内で一意。利用者に見える | 実測 |
| `source` (必須) | `"./..."` の相対パスか source object (下の節) | 実測 |
| `description` | plugin の説明。install 前の一覧は entry の値を表示する | docs |
| `version` | 書くと pin になる。**plugin.json 側に書く** (`version-placement.md`) | 実測 |
| `displayName` | UI の表示名 (空白・大文字可)。名前空間や検索には使われない。要 CLI ≥ 2.1.143 | 実測 (受理)。版の下限は docs |
| `author` / `homepage` / `repository` / `license` / `keywords` / `category` / `tags` | 一覧と検索用のメタデータ | 実測 (受理) |
| `strict` | `false` で marketplace entry 側が部品の定義の権威になる (既定 `true`) | 実測 (受理のみ) |
| `defaultEnabled` | install 直後に有効にするか (既定 `true`)。plugin.json の同名キーより優先。要 CLI ≥ 2.1.154 | 実測 (受理のみ)。版の下限は docs |
| `dependencies` | 依存する plugin | docs |
| `engines` | `{"claude-code": "<semver range>"}`。要 CLI ≥ 2.1.323。付けると 2.0.15〜2.1.75 は marketplace 全体を拒否する | 実測 (受理のみ)。版の範囲は docs |
| `relevance` | `topic` と `signals` を持つ object。それ以外の型は warning のうえ無視 | 実測 |
| `metadata` | 自由形式。CLI は読まない | 実測 (受理) |
| `headers` / `headersHelper` | `archive` source のダウンロード時に送る HTTP ヘッダー。要 CLI ≥ 2.1.238。`archive` 以外の entry に書くと validate が「no effect」の warning | 実測 (warning)。版の下限は docs |

- 部品のパス (`skills` / `commands` / `agents` / `hooks` / `outputStyles` / `themes`) も entry に書ける。
  plugin.json がある場合にどちらが効くかは `strict` が決める (docs のみ)
- `mcpServers` / `lspServers` / `userConfig` / `channels` は、plugin.json が無いときだけ entry 側が効く (docs のみ)
- entry の `workflows` は docs の列挙に無い。2.1.332 で `Unknown field` の warning が出なかったことだけが根拠
- 「受理」は validate が何も言わなかったという意味で、実行時に効くことの確認ではない

## source の形

確認: docs 2026-12-01。形は増える。件数を前提にせず、新しく書くときは docs の表を見る。

| source | 書き方 | 用途 |
|---|---|---|
| 相対パス | `"./plugins/<name>"` (`./` で始める) | 同じ marketplace の中の plugin。marketplace root から解決する (`.claude-plugin/` からではない) |
| `github` | `{"source": "github", "repo": "owner/repo", "ref"?, "sha"?}` | GitHub の repo |
| `url` | `{"source": "url", "url", "ref"?, "sha"?}` | 任意の git URL |
| `git-subdir` | `{"source": "git-subdir", "url", "path", "ref"?, "sha"?}` | monorepo の一部 (sparse clone) |
| `npm` | `{"source": "npm", "package", "version"?, "registry"?}` | npm package |
| `archive` | `{"source": "archive", "url", "sha256"?}` | HTTPS の zip。git / npm の無い環境でも入る |
| `command` | `{"source": "command", "command", "timeout"?, "mode"?}` | ローカルのコマンドの出力を plugin のディレクトリにする。session ごとに 1 回実行し直す |

- git 系で `ref` と `sha` を両方書くと、`sha` が有効な pin になる
- `command` source は version pin の例外 (version に生成物の hash が常に含まれる)
- `archive` / `command` の版の下限は、2026-08-16 の docs には 2.1.224 / 2.1.229 とあった。現行の docs には版の表記が無い

## plugin.json

確認: docs 2026-12-01 / CLI 2.1.332。

- `name` が必須。`version` / `description` / `author` が無いと、それぞれ warning が出る (実測)
- 未知のキーは warning で、load 時は無視される (実測)
- `agents` はディレクトリを指せない。`.md` ファイルを指定する (実測)
- `themes` / `monitors` は `experimental.themes` / `experimental.monitors` へ移行中。top-level も読まれるが
  warning が出て、将来は削除される予定 (実測)
- `workflows` は validate がキーを認識する (実測)。置き場は `workflows/` の `.js` (docs のみ)
- 置き換える型 (`commands` / `agents` / `outputStyles` / `workflows`) を書くと、既定のフォルダは
  走査されない。`skills` は既定のフォルダに追加。`hooks` / `mcpServers` / `lspServers` はマージ (docs のみ)
- **`rules` は配れない**: manifest の `rules` キーは未知のキーとして無視され、plugin 直下の `rules/` も
  読まれない (2.1.332 実測)。plugin の中の `CLAUDE.md` も読まれない (docs)。常に効かせたい指示は
  skill か hook にする
- plugin の `settings` (plugin root の `settings.json` か manifest の `settings`) は docs の plugin 系ページに
  記載が無く、changelog の 2.1.118 に「Plugins can ship `settings.json` for default configuration」と
  あるだけ。2.1.332 の実測で効いたのは `agent` だけで、`env` / `model` / `permissions.deny` は validate が
  何も言わないが、実行時にも効かなかった

## 名前の予約

### marketplace 名

確認: docs 2026-12-01 / CLI 2.1.332。docs の一覧 (予約名は増える傾向にある):

`claude-code-marketplace` / `claude-code-plugins` / `claude-plugins-official` / `claude-plugins-community` /
`claude-community` / `anthropic-marketplace` / `anthropic-plugins` / `agent-skills` / `anthropic-agent-skills` /
`knowledge-work-plugins` / `life-sciences` / `claude-for-legal` / `claude-for-financial-services` /
`financial-services-plugins` / `first-party-plugins` / `claude-tag-plugins` / `healthcare` /
`anthropic-plugin-directory` / `claude-plugin-directory`、marketplace 以外の plugin 用の
`inline` / `builtin` / `skills-dir` / `synced` / `claude-plugin-test`、
JavaScript の組み込みの名前 (`constructor` / `toString` など。要 CLI ≥ 2.1.296)。

公式・コミュニティ・directory の名前の予約は、marketplace の source が `github.com/anthropics/` 配下の
`github` / `git` source なら外れる (docs のみ)。

ほかにも次の名前は拒否される (docs のみ): 公式の偽装と見なせる名前 (例: `official-claude-plugins` /
`claude-plugins-v2`)、非 ASCII 文字を含む名前、予約名の別綴り (`claude.code.plugins` など)、`claudeai-` で
始まる名前、GitHub marketplace の download folder 名 `<owner>-<repo>`。docs では、これらの多くを拒否するのは
`claude plugin marketplace add` (登録時) で、既に登録済みなら読み込まれなくなる。

**`claude plugin validate` は予約名を網羅しない**:

| 名前 | validate の結果 | 版 |
|---|---|---|
| `inline` | error (`reserved for --plugin-dir session plugins`) | 2.1.332 |
| `claude-plugins-official` | 何も出ない | 2.1.332 |
| `first-party-plugins` | 何も出ない | 2.1.332 |
| `healthcare` | 何も出ない | 2.1.332 |
| `claudeai-foo` | 何も出ない | 2.1.332 |
| `constructor` / `toString` / `hasOwnProperty` / `valueOf` | 何も出ない | 2.1.333 |

validate が通っても、予約名でないことの保証にはならない (`marketplace add` での挙動は確かめていない)。

`new_marketplace.py` は docs の一覧にある名前と `claudeai-` 始まりだけを弾く (偽装・別綴りは見ない)。

### plugin 名

確認: CLI の validate の error の文面と実測 (2026-12-01、2.1.332 と 2.1.333 で同じ結果)。docs の plugin 系
ページには記載が無い。

Anthropic 自身の plugin と見間違える名前は、plugin.json でも marketplace の entry でも指摘される。
文面は 2 種類あり、重さが違う:

- **error** — `Plugin name "..." is reserved: it passes as one of Anthropic's own.` 文面にある規則:
  - `claude-` / `anthropic-` / `anthropics-` / `cc-plugin-` で始まる
  - `claude` / `anthropic` / `anthropics` / `claude-code` / `claude-mods` そのもの。ハイフンを除いた形で照合される
    (`claudecode` / `clau-de` / `claudemods` も error。2.1.337 実測)
  - `official` と `claude` / `anthropic` が**隣り合う** (`my-claude-official` / `x-official-anthropic`。文面は
    `put "official" beside "claude" or "anthropic"`)。2.1.337 の実測では、ハイフンを除いた形に `officialclaude` /
    `claudeofficial` / `officialanthropic` / `anthropicofficial` が入れば error (`claudeofficial` / `x-claudeofficial` /
    `officialclaudex`。`anthropicsofficial` は何も出ない)
  - 接頭辞の字の間のハイフンは有っても無くても同じ (`ccplugin-kit` / `cl-aude-notes` が error)。接頭辞の直後のハイフンは要る
    (`claudes-notes` / `cc-pluginx` は何も出ない) (2.1.337 実測)
- **warning** (exit 0) — `Plugin name "..." reads as one of Anthropic's own.` `claude` / `anthropic` /
  `anthropics` が**ハイフンで区切った語として、どの位置にあっても**出る。`official` と離れている名前
  (`official-x-claude`) もこちら

| 名前 | 結果 |
|---|---|
| `claude-ish` / `anthropic-ish` / `cc-plugin-kit` / `my-claude-official` / `x-official-anthropic` | error (`is reserved`) |
| `ccplugin-kit` / `claudecode` / `clau-de` / `claudeofficial` / `cl-aude-notes` | error (ハイフンを除いた形で照合される。2.1.337) |
| `my-claude-notes` / `notes-for-claude` / `my-claude` / `my-anthropic` / `x-anthropics-y` / `official-x-claude` | warning (`reads as one of Anthropic's own`) |
| `claudenotes` / `claudes-notes` / `my-claude2` / `claudecode-x` / `clauded` / `my-claudecode` / `cc-pluginx` / `anthropiccode` | 何も出ない (語の一部に含むだけ) |
| `cc-devtool` / `cc-plugin` / `plugin-kit` / `official-tools` | 何も出ない |

`new_plugin.py` は、上の error の規則と、warning になる語の規則を検査し、どちらの名前も作らない (warning を 0 に
保つため)。網羅ではない (2.1.337 の実測で写した規則だけを見る)。最後は `claude plugin validate` の結果に任せる。
