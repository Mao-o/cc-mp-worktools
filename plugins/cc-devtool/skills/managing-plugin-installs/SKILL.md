---
name: managing-plugin-installs
description: |
  Claude Code の marketplace / plugin の追加・インストール・有効化・アンインストール・更新を、どの scope
  (user / project / local / managed) にどの経路 (`/plugin` の画面・`claude plugin` CLI・settings.json の直書き) で
  行うかを使い分けるための手引き。チームへの共有 (`extraKnownMarketplaces` / `enabledPlugins`)、auto-update の既定と
  止め方、`/reload-plugins`、marketplace を消したときの plugin の扱い、アンインストール後の cache の残り方を扱う。
  Use when: marketplace や plugin を追加・削除・更新する、scope を選ぶ、チームの repo に plugin を仕込む、
  auto-update が効かない・止めたい、plugin を消したのに残っている。
  Triggers: marketplace 追加, plugin インストール, plugin アンインストール, plugin アップデート, auto-update,
  /reload-plugins, extraKnownMarketplaces, enabledPlugins, plugin scope, チームで plugin 共有, plugin cache,
  DISABLE_AUTOUPDATER
---

# plugin のインストールと管理

細かい挙動 (auto-update の内部・環境変数・確認した版) は [references/updates-and-cache.md](references/updates-and-cache.md)、
症状からの逆引きは [references/troubleshooting.md](references/troubleshooting.md) にある。
コマンドの綴りは手元の `claude plugin --help` / `claude plugin <sub> --help` が最終の根拠。

## scope

| scope | ファイル | 用途 | git で共有 |
|---|---|---|---|
| user | `~/.claude/settings.json` | 自分の全プロジェクト | しない |
| project | `.claude/settings.json` | プロジェクト・チームで共有 | する (commit する) |
| local | `.claude/settings.local.json` | このプロジェクトで自分だけ | しない |
| managed | `managed-settings.json` | 組織が強制する (IT が配る) | IT が管理 |

優先は managed が最上位で、その下に local と project、最後に user。managed の有効化・無効化は他の scope を上書きする。

## 3 つの経路

| 操作 | 画面 (`/plugin`) | CLI | settings.json の直書き |
|---|---|---|---|
| marketplace の追加 | `/plugin marketplace add <source>` (scope は画面で選ぶ) | `claude plugin marketplace add <source> [--scope user\|project\|local]` | `extraKnownMarketplaces` |
| plugin の install | `/plugin install <plugin>@<marketplace>` | `claude plugin install <plugin>@<marketplace> [--scope ...]` | `enabledPlugins` |
| 有効化・無効化 | `/plugin` の画面 | `claude plugin enable` / `disable` | `enabledPlugins` の `true` / `false` |
| uninstall | `/plugin uninstall <plugin>@<marketplace>` | `claude plugin uninstall <plugin>@<marketplace> [--scope ...] [--keep-data]` | entry を消す |
| marketplace の削除 | `/plugin marketplace remove <name>` | `claude plugin marketplace remove <name> [--scope ...]` (省略で全 scope から) | entry を消す |
| 一覧 | `/plugin` の Installed | `claude plugin list` / `claude plugin marketplace list` | — |

- 既定の scope はどれも user
- `<source>` は `owner/repo` (GitHub)、git の URL、ローカルのパス。GitHub の ref を固定するなら `owner/repo@<ref>`、
  git URL なら `#<ref>`
- スラッシュコマンドには `--scope` が無い (画面で選ぶ)
- CLI の update は「restart required to apply」と案内する。起動し直すか `/reload-plugins` を打つ

## チームで共有する (settings.json の直書き)

`.claude/settings.json` に書いて commit する:

```json
{
  "extraKnownMarketplaces": {
    "team-tools": {
      "source": { "source": "github", "repo": "example-org/claude-plugins" }
    }
  },
  "enabledPlugins": {
    "formatter@team-tools": true
  }
}
```

| 書いたもの | 利用者の手元で起きること |
|---|---|
| `extraKnownMarketplaces` だけ | フォルダを trust したときに、marketplace を入れるか聞かれる (飛ばせる) |
| `enabledPlugins` も | 確認なしで有効になる |

- `enabledPlugins` のキーは必ず `<plugin>@<marketplace>`。plugin 名だけでは効かない
- 利用者に選ばせたいなら `extraKnownMarketplaces` だけ、必須の plugin なら両方を書く
- trust する前は settings.json の内容が適用されない

## 外すとき

- **project scope の plugin を `/plugin uninstall` すると、`.claude/settings.json` ではなく `.claude/settings.local.json` に
  無効化を書く** (チームの設定を勝手に書き換えない)。チーム全員から外すなら、`.claude/settings.json` の entry を消して commit し、
  各自に uninstall してもらう (設定の削除が各自の手元で自動的に無効化まで進むかは docs に明記が無い)
- **marketplace を削除すると、そこから入れた plugin も一緒にアンインストールされる。** 残したい plugin は先に別の source から入れ直す
- 最後の scope から uninstall すると、plugin の data (`${CLAUDE_PLUGIN_DATA}`) も消える。残すなら `--keep-data`
- uninstall した版は `~/.claude/plugins/cache/` にしばらく残る (並行するセッションを壊さないため)。すぐ消したいとき、
  plugin が表示されないなどのトラブルのときは `~/.claude/plugins/cache` を消してよい (公式の案内にある手順)

## 更新

- **version が上がらない限り、更新は届かない。** plugin.json の `version` が同じなら、新しい commit があっても「変更なし」と
  判定される。配る側はリリースのたびに version を上げる
- auto-update は起動時にだけ走り、更新を取っても **`/reload-plugins` を打つまで今のセッションには反映されない**
- 既定で auto-update が有効なのは公式の marketplace だけ。自作・第三者の marketplace は、`/plugin` の画面
  (Marketplaces → 対象 → auto-update) で有効にする
- 手動の更新:

  ```bash
  claude plugin marketplace update [<marketplace>]   # 省略で全部
  claude plugin update <plugin>@<marketplace>
  ```

  そのあと `/reload-plugins`

止め方・環境変数・`ref` / `sha` の固定の挙動は [references/updates-and-cache.md](references/updates-and-cache.md)。

## 用途別の早見表

| やりたいこと | 手段 |
|---|---|
| 自分の全プロジェクトで試す | `/plugin install` (user) |
| このプロジェクトに入れてチームで共有 | `claude plugin install ... --scope project` を打って `.claude/settings.json` を commit |
| このプロジェクトで自分だけ試す | `--scope local` |
| repo を開いた人に marketplace を案内する | `.claude/settings.json` に `extraKnownMarketplaces` を書いて commit |
| 組織で強制する | managed settings |
| 開発中の plugin をそのセッションだけ読み込む | `claude --plugin-dir <plugin のパス>` (settings に何も書かない。手順は verifying-plugin-hooks skill) |
