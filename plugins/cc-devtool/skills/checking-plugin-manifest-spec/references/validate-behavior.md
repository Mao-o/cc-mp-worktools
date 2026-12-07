# `claude plugin validate` の読み方と、記述を確かめ直す手順

目次: 判断の順序 / 出力の構造 (オプション) / よく出る指摘と直し方 / 記述を確かめ直す: 再 probe スクリプト /
確認の履歴

## 判断の順序

仕様の記述が食い違ったときは、上から順に信じる。

1. **`claude plugin validate` の実測**
2. **公式 docs** (`https://code.claude.com/docs/en/plugins/...` を逐語で読む。要約を経由すると項目が抜ける)
3. **公式の例** (`claude-plugins-official` の marketplace など)

- 公式の例と docs と CLI は食い違うことがある。CLI 2.1.101 では、公式の marketplace 自体が
  `Unrecognized keys: "$schema", "description"` の error になっていた (2026-04-12 実測)
- **validate が何も言わないことは、その設定が効く根拠にならない。** 未知のキーは warning を出して
  load 時に無視されるだけ。plugin の `settings.json` の `env` / `model` / `permissions.deny` は validate が
  何も言わないが、実行時にも効かなかった (2.1.332 実測)。効くかどうかは実際に起動して確かめる
  (verifying-plugin-hooks skill)
- **予約名は validate が網羅しない** (同じディレクトリの `marketplace-schema.md` の「名前の予約」)

## 出力の構造 (CLI 2.1.332、2026-12-01 実測)

```
Validating plugin manifest: <path>/.claude-plugin/plugin.json

⚠ Found 1 warning:                      ← manifest の warning (✘ Found N errors: なら error)

  ❯ bogus: Unknown field 'bogus'. Claude Code ignores it at load time.

ℹ Advice (does not change the verdict):  ← 助言。判定に影響しない
  ❯ .../README.md: This README has no line that installs ...

Provides:                                 ← plugin が提供する部品の一覧
  ❯ hooks: PostToolUse Write|Edit command "..."

Plugin directory checks for <path>. ...  ← 提出向けの検査の塊 (下の節)
...
These plugin directory checks do not change the result below.

The directory also runs a safety scan and a policy review that this command does not.

✔ Validation passed with warnings         ← 判定の行
```

- 判定の行は `✔ Validation passed` / `✔ Validation passed with warnings` / `✘ Validation failed` の 3 つ。
  error のときだけ exit 1。warning では exit 0
- marketplace root を validate すると、entry が指す plugin の plugin.json も検査する。
  その指摘は `plugins[0] plugin.json → <key>` の形で出る
- **Plugin directory checks の塊**: 公式の plugin directory (提出先のカタログ) が提出を拒む項目
  (README・LICENSE が無い) と warning (icon が無い `ICON_MISSING` など) を、plugin の validate のたびに出す。
  本文に書いてあるとおり、終了コードを変えない。README や LICENSE は repository root にあれば足りる。
  `About these checks:` の小見出しが入ることもある
- `Hosts not declared: list what these parts reach under "network.hosts" in plugin.json` という行が、
  hook や MCP を持つ plugin で出る。warning ではない
- 塊の中の文字列 `warning` を grep して warning の有無を決めると、directory checks の `ICON_MISSING` を
  拾って誤判定する。判定の行か、塊を落とした残りの見出し (`⚠ Found N warnings:`) で決める
  (同梱の hook と `validate_all.py` はそうしている)

### オプション (`claude plugin validate --help`、2.1.332)

| オプション | 効果 |
|---|---|
| `--strict` | warning も error として exit 1 にする。CI で未知のキーやメタデータの欠けを落としたいとき |
| `--profile directory` | plugin directory が提出を拒む項目でも exit 1 にする。`--strict` と併せると、その warning でも落ちる |
| `--json` | 結果を JSON で出す (終了コードは同じ) |

古い CLI にこれらがあるとは限らない (CI で使うなら、固定した版で `--help` を確かめる)。

## よく出る指摘と直し方

| 指摘 | 直し方 |
|---|---|
| `plugin.json → version: No version specified` | plugin.json に `"version": "0.1.0"` を書く |
| `plugin.json → description` / `author` が無い | plugin.json に書く |
| `No marketplace description provided` | marketplace.json の `metadata.description` か top-level `description` に書く |
| `plugins[N].version: Entry declares version ...` | entry の `version` を消す (plugin.json 側にまとめる) |
| `Unknown field '<key>'` | 綴りの誤りか、手元の CLI が知らないキー。docs を確かめ、CLI が知らないなら書かない |
| `Plugin name "..." is reserved` | Anthropic 自身の plugin と見間違える名前 (`claude-` 始まりなど)。別の名前にする |
| `Plugin name "..." reads as one of Anthropic's own` (warning) | `claude` / `anthropic` / `anthropics` が語として入っている。その語を外す |
| `Marketplace name "..." is reserved` | 予約名。別の名前にする |
| `Marketplace has no plugins defined` (warning) | plugin が 0 個。plugin を足す |
| `'relevance' must be an object containing topic and signals` | object にするか、消す |
| `name` の kebab-case 違反 | `^[a-z][a-z0-9]*(-[a-z0-9]+)*$` に合わせる |

## 記述を確かめ直す: 再 probe スクリプト

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/probe_cli_spec.py"          # 結果を読める形で出す
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/probe_cli_spec.py" --json   # 機械で比べたいとき
```

一時ディレクトリに試験用の marketplace / plugin を場面ごとに作って validate し、終わったら消す
(`--keep` で残す)。install はしない。場面:

| 場面 | 2.1.332 の結果 (2026-12-01) |
|---|---|
| `known-keys`: docs にある任意のキーを top-level と entry に並べる | すべて何も出ない |
| `unknown-keys`: 未知のキーを top-level・entry・plugin.json に置く | 3 つとも `Unknown field` の warning |
| `version-mismatch`: entry と plugin.json の version が違う | warning |
| `version-equal`: entry と plugin.json の version が同じ | 何も出ない |
| `version-entry-only`: version を entry にだけ書く | plugin.json 側の warning |
| `relevance-bad-type`: entry の relevance が数値 | warning |
| `reserved-inline` | error |
| `reserved-claude-plugins-official` / `-first-party-plugins` / `-healthcare` / `-claudeai-foo` / `-constructor` | 何も出ない (`constructor` は 2.1.333 で確認) |
| `plugin-name-claude-helper`: `claude-` で始まる plugin 名 | error (`is reserved`。2.1.333 で確認) |
| `plugin-name-my-claude-official`: `official` と `claude` が隣り合う plugin 名 | error (`is reserved`。2.1.333 で確認) |
| `plugin-name-official-x-claude`: `official` と `claude` が離れている plugin 名 | warning (`reads as one of Anthropic's own`。2.1.333 で確認) |
| `plugin-name-my-claude-notes`: `claude` を語として含む plugin 名 | warning (`reads as one of Anthropic's own`。2.1.333 で確認) |
| `plugin-name-claudenotes`: `claude` を語の一部に含むだけの plugin 名 | 何も出ない (2.1.333 で確認) |
| `plugin-name-claudecode` / `-clau-de` / `-claudeofficial` / `-ccplugin-kit`: ハイフンを除くと予約名・接頭辞・`official` との組になる plugin 名 | error (`is reserved`。2.1.337 で確認) |

CLI の版が変わったら走らせ、上の表と比べる。違っていたら、この references の記述が古い。
実行には 10 秒ほどかかる (validate 1 回が 0.5〜0.6 秒、2.1.332 実測)。

## 確認の履歴

| 日付 | CLI | 分かったこと |
|---|---|---|
| 2026-04-12 | 2.1.101 | top-level の `$schema` / `description` が `Unrecognized keys` の error。公式の marketplace も同じ error |
| 2026-06-13 | 2.1.175 | top-level の `$schema` / `description` / `version` を受理するようになった。docs も任意のキーに載せた (`metadata` 下は後方互換) |
| 2026-12-01 | 2.1.332 | 未知のキーは error ではなく warning。`owner.url` / `forceRemoveDeletedPlugins` / `renames` / entry の `engines` / `defaultEnabled` / `metadata` などを受理。version が同じ値なら warning なし。plugin 名の予約が error になる。`claude-plugins-official` という marketplace 名に validate は何も言わない。出力に directory checks の塊・Advice・Provides がある (どの版で加わったかは確かめていない) |
| 2026-12-01 | 2.1.333 | plugin 名に `claude` / `anthropic` / `anthropics` が語として入ると `reads as one of Anthropic's own` の warning (2.1.332 でも同じ)。marketplace 名 `constructor` などに validate は何も言わない。plugin が 0 個の marketplace は `Marketplace has no plugins defined` の warning |

逆向きの食い違いもある: plugin の `settings` (`settings.json`) は CLI が認識するが、docs の plugin 系ページに
記載が無く、changelog (2.1.118) にしか出てこない (2026-12-01 時点)。
