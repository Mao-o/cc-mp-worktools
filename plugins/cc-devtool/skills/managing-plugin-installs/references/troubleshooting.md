# 症状からの逆引き

| 症状 | 原因と対処 |
|---|---|
| `--plugin-dir` で読み込んだ plugin が settings に残らない | 仕様 (そのセッションだけ)。残すなら `/plugin install` か `claude plugin install` |
| managed で有効にされた plugin を画面から無効にできない | managed が最上位。user / project / local の `false` は効かない。管理者に頼む |
| `.claude/settings.json` に書いた marketplace が認識されない | フォルダの trust を承認していない。trust する前は適用されない |
| `enabledPlugins` の plugin が有効にならない | キーが `<plugin>@<marketplace>` の形になっていない |
| `strictKnownMarketplaces` を user / project に書いたが効かない | managed 専用のキー |
| `--scope` を渡したのに効かない | スラッシュコマンド (`/plugin ...`) には `--scope` が無い。`claude plugin ...` で使う |
| project scope の plugin を `/plugin uninstall` したのに `.claude/settings.json` が変わらない | 仕様。無効化は `.claude/settings.local.json` に書かれる |
| marketplace を消したら plugin まで消えた | 仕様。marketplace の削除はそこから入れた plugin もアンインストールする |
| plugin を消してもディスクが空かない | 7 日間は cache に残る。急ぐなら `~/.claude/plugins/cache` を消す |
| 自作の marketplace が auto-update されない | 自作・第三者の marketplace は既定で無効。`/plugin` の画面で有効にする |
| push したのに更新が届かない | plugin.json の `version` が同じ。上げてからリリースする |
| 更新の通知が出たのに挙動が変わらない | `/reload-plugins` を打っていない (または起動し直していない) |
| 起動したら plugin のディレクトリが空になった | git の pull / clone に失敗した。`CLAUDE_CODE_PLUGIN_KEEP_MARKETPLACE_ON_FAILURE=1` で前の cache を保つ |
| 大きい marketplace の更新が時間切れになる | `CLAUDE_CODE_PLUGIN_GIT_TIMEOUT_MS` (ミリ秒) を延ばす |
| 起動が遅い (auto-update を待ちたくない) | `DISABLE_AUTOUPDATER=1` で止め、必要なときに手動で update |
| plugin の data を残してアンインストールしたい | `claude plugin uninstall <plugin>@<marketplace> --keep-data` |
