---
name: validating-plugins
description: |
  marketplace と、その entry が指す plugin をまとめて `claude plugin validate` にかけ、error / warning を
  plugin ごとに整理して報告する。毎回出る「Plugin directory checks」の塊 (README / LICENSE / icon など、終了コードを
  変えない提出向けの検査) を落として読み、warning の意味と直し方を示す。entry の無い plugin ディレクトリも見つける。
  Use when: marketplace 全体を一括で検証する、validate の warning や error の意味を知りたい、公開・PR の前に
  manifest を確かめる、CI に validate を入れる。
  Triggers: 全部 validate, 一括検証, validate all, plugin validate, validate の warning, validate の error,
  Validation failed, Unknown field, warning ゼロ, manifest の検証
allowed-tools: Read Bash(python3 "${CLAUDE_PLUGIN_ROOT}/scripts/validate_all.py") Bash(python3 "${CLAUDE_PLUGIN_ROOT}/scripts/list_plugins.py")
---

# marketplace と plugin をまとめて validate する

## 手順

1. cwd が marketplace root なら、そのまま走らせる (別の場所なら `--root <marketplace root>` を付ける):

   ```bash
   python3 "${CLAUDE_PLUGIN_ROOT}/scripts/validate_all.py"
   python3 "${CLAUDE_PLUGIN_ROOT}/scripts/list_plugins.py"
   ```

2. `validate_all.py` の出力を読む:
   - 行頭の `==` の行が対象ごとの結果 (`✓` ok / `⚠` warning / `✘` error)。ok 以外は validate の出力を字下げして続ける
   - 「対象にしなかったもの・気になる点」に、source が github などで手元に実体が無い entry、source のディレクトリが
     無い entry、plugin.json はあるのに entry が無いディレクトリが出る
   - 最終行が `OK: ...` か `FAIL: ...`。exit 0 = error なし、1 = error あり、2 = `claude` が無い・marketplace.json が無い
3. 指摘ごとに直し方を示す (下の表と、checking-plugin-manifest-spec skill の `validate-behavior.md`)。直すのは利用者が
   了承してから
4. 直したら同じコマンドで走らせ直す

オプション:

| オプション | 用途 |
|---|---|
| `--strict` | warning も失敗に数える (warning を 0 に保つ運用、CI) |
| `--keep-directory-checks` | 提出向けの検査の塊も見る (公式の plugin directory に出す前) |
| `--timeout <秒>` | 1 回の validate の制限 (既定 60) |

## warning の読み方

- **warning は exit を変えない。** `claude plugin validate` は error のときだけ exit 1 を返す。warning を放置すると
  本当の欠落 (version / description / author の書き忘れ) が埋もれるので、0 に保つ
- **validate が何も言わないことは、その設定が効く根拠にならない。** 未知のキーは warning を出して load 時に無視される。
  効くかは verifying-plugin-hooks skill の手順で起動して確かめる
- **予約名は validate が網羅しない。** 通っても予約名でない保証にはならない
- **出力の文字列 `warning` を grep して判定しない。** Plugin directory checks の塊にも `warning` が出る (`ICON_MISSING`
  など)。判定の行 (`✔ Validation passed with warnings` など) か、塊を落とした残りの見出しで決める

よく出る指摘:

| 指摘 | 直し方 |
|---|---|
| `plugin.json → version: No version specified` | plugin.json に `"version"` を書く (entry ではなく) |
| `plugins[N].version: Entry declares version ...` | entry の `version` を消す |
| `No marketplace description provided` | `metadata.description` (か top-level `description`) を書く |
| `Unknown field '<key>'` | 綴りの誤りか、手元の CLI が知らないキー。docs を確かめ、効かないなら消す |
| `Plugin name "..." is reserved` | Anthropic 自身の plugin と見間違える名前 (`claude-` 始まりなど)。改名する |
| `Plugin name "..." reads as one of Anthropic's own` (warning) | `claude` / `anthropic` / `anthropics` が語として入っている (`my-claude-notes` など)。その語を外して改名する |
| `Marketplace name "..." is reserved` | 予約名。改名する |
| `Marketplace has no plugins defined` | plugin が 0 個の marketplace。plugin を足す |

ほかの指摘と、出力の構造 (Advice・Provides・directory checks) は checking-plugin-manifest-spec skill の
`validate-behavior.md` にある。

## 報告の形

```
## validate の結果: <marketplace 名>

- marketplace: ✓ / ⚠ n 件 / ✘ n 件
- plugin <名前>: ✓ / ⚠ n 件 / ✘ n 件
  - (指摘と直し方)
- 対象にしなかったもの: (あれば)

次にすること: (あれば)
```

## 関連

- manifest を編集するたびの validate は、cc-devtool の PostToolUse hook が自動でかける (error / warning のときだけ
  知らせ、block はしない)。この skill は marketplace 全体を見直すときに使う
- CI で落としたいなら、`claude plugin validate --strict <path>` を marketplace root と各 plugin に対して走らせる。
  CLI の版を固定しないと、同じ commit でも実行日によって結果が変わる
