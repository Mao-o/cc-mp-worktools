# auto-update・環境変数・cache の細かい挙動

根拠の種類を項目ごとに付けている (docs = 公式 docs の記述、実測 = CLI で観測)。docs の出典は
`https://code.claude.com/docs/en/discover-plugins` / `settings` / `plugins/loading` / `plugins/cli-reference` /
`plugins/troubleshooting`。食い違ったら手元の CLI の挙動を信じる。

目次: auto-update の既定 / いつ・どう走るか / 止め方と粒度 / 環境変数 / ref と sha の固定 / CLI のサブコマンド / cache

## auto-update の既定 (docs)

| marketplace の種類 | 既定 |
|---|---|
| 公式の Anthropic の marketplace | 有効 |
| 第三者の marketplace (他人の GitHub の repo など) | 無効 |
| 自作・組織内のローカルの marketplace | 無効 |

## いつ・どう走るか (docs)

| 項目 | 内容 |
|---|---|
| きっかけ | 起動時だけ (バックグラウンド)。セッション中に定期的に走る仕組みの記載は無い |
| 方法 | `git pull`。失敗したら古い clone を消して clone し直す。ref を追う plugin は起動のたびに clone し直す |
| 制限時間 | git の操作全体で既定 120 秒 |
| 失敗したとき | 既定では plugin のディレクトリが空になる (起動は止まらない) |
| 更新を取ったあと | 通知が出て `/reload-plugins` を促す (自動では反映しない) |

## 止め方と粒度

| 手段 | marketplace ごと | 全体 |
|---|---|---|
| `/plugin` の画面 (Marketplaces → 対象 → auto-update) | できる | — |
| settings.json の `extraKnownMarketplaces.<name>.autoUpdate` | できる | — |
| `claude plugin marketplace` のサブコマンド | 無い | — |
| 環境変数 | 無い | `DISABLE_AUTOUPDATER` など (下の節) |

- `extraKnownMarketplaces.<name>.autoUpdate` は、`/plugin` の画面で切り替えると書き込まれるキー
  (CLI 2.1.105 で 2026-04-15 に実測)。当時の docs のスキーマには載っていなかった。スクリプトで切り替えるなら、
  settings.json のこのキーを書き換える:

  ```bash
  python3 - <<'EOF'
  import json, pathlib
  p = pathlib.Path.home() / ".claude" / "settings.json"
  s = json.loads(p.read_text(encoding="utf-8"))
  s.setdefault("extraKnownMarketplaces", {}).setdefault("my-market", {})["autoUpdate"] = True
  p.write_text(json.dumps(s, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
  EOF
  ```

  (`my-market` の entry に `source` が無い状態で書き足すと壊れた entry になる。既にある marketplace に対してだけ使う)

## 環境変数 (docs)

| 変数 | 効果 |
|---|---|
| `DISABLE_AUTOUPDATER=1` | Claude Code 本体と plugin の自動更新をまとめて止める |
| `FORCE_AUTOUPDATE_PLUGINS=1` | `DISABLE_AUTOUPDATER=1` のときも plugin の自動更新だけは続ける |
| `CLAUDE_CODE_PLUGIN_GIT_TIMEOUT_MS` | git の操作の制限時間 (ミリ秒、既定 120000) |
| `CLAUDE_CODE_PLUGIN_KEEP_MARKETPLACE_ON_FAILURE=1` | 更新に失敗したとき、空にせず前の cache のまま続ける |

使い分け:

| 状況 | 設定 |
|---|---|
| 本番で壊れる更新を避けたい・起動を速くしたい | `DISABLE_AUTOUPDATER=1` で止め、必要なときに手動で update |
| 本体は固定し、plugin だけ追う | `DISABLE_AUTOUPDATER=1` + `FORCE_AUTOUPDATE_PLUGINS=1` |
| ネットワークが不安定 | `CLAUDE_CODE_PLUGIN_KEEP_MARKETPLACE_ON_FAILURE=1` |
| 大きい repo で 120 秒を超える | `CLAUDE_CODE_PLUGIN_GIT_TIMEOUT_MS=300000` など |

## ref と sha の固定 (docs)

- `ref` (branch など): auto-update でその ref の最新 commit を取る。起動のたびに clone し直す
- `sha` (commit): 固定のまま変わらない。`ref` と両方を書くと `sha` が効く
- どちらでも、**plugin.json の `version` が同じなら「変更なし」と判定されて取り込まれない**

## CLI のサブコマンド (CLI 2.1.332 の `--help`、2026-12-01)

- `claude plugin`: `install` / `uninstall` (`remove`) / `enable` / `disable` / `update` / `list` / `details` / `validate` /
  `marketplace` ほか
- `claude plugin marketplace`: `add` / `list` / `remove` (`rm`) / `update`
- `claude plugin marketplace remove --scope <scope>` がある (省略で全 scope から消す)。以前の docs では
  「remove に --scope は無い」とされていた
- `claude plugin uninstall`: `-s, --scope` (既定 user) / `--keep-data` / `--prune` (要らなくなった依存も消す) / `--json`
- `claude plugin update`: `-s, --scope` (既定は自動判定) / `--json`。適用には再起動が要ると案内する
- `claude plugin list`: インストール済みの一覧。`--available --json` で marketplace にある未インストールの plugin も出す

## cache (docs)

- plugin は `~/.claude/plugins/cache/` にコピーされて使われる。plugin root の外を相対パスで指すと壊れるのはこのため
- uninstall した版は orphaned の印が付き、7 日後に自動で消える (並行するセッションを壊さないための猶予)
- すぐ消したいとき・plugin が表示されないなどのトラブルのときは `~/.claude/plugins/cache` を消してよい
- plugin の data は `~/.claude/plugins/data/<id>/` (`${CLAUDE_PLUGIN_DATA}`)。最後の scope から uninstall すると消える
  (`--keep-data` で残す)
