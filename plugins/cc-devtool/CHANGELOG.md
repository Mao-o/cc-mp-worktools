# Changelog

## 0.1.2

- 修正: `new_plugin.py` が、`metadata.pluginRoot` に `..` を含む指定 (`./x/../plugins`)・絶対パス・空の段や `.` の段・
  バックスラッシュがあるとき、entry の `source` を名前だけにして書き、exit 0 で終わっていた。CLI (2.1.337 で確認) は
  そういう pluginRoot では名前だけの `source` を解決せず、作る前に通っていた `claude plugin validate` が error になる。
  その場合は、実体の置き場所への root からの相対パス (`./plugins/<名前>`) を書く (`./` で始まる `source` は pluginRoot に
  関係なく root から解決される)。素直な pluginRoot (`./plugins` など) と pluginRoot なしの出力は変わらない。
  README と scaffolding-plugins skill に反映
- 修正: plugin 名の検査 (`kit_common.check_plugin_name`) が、CLI が `is reserved` の error にする名前を通していた
  (`claudecode` / `clau-de` / `claudeofficial` / `x-claudeofficial` / `official-claudecode` / `ccplugin-kit`)。CLI は
  ハイフンを除いた形でも照合するので、名前全体・接頭辞 (字の間のハイフンは有っても無くても同じ)・`official` との組を
  ハイフンを除いて見る。`claudenotes` / `my-claudecode` / `cc-pluginx` など、CLI が何も出さない名前は通す。
  確かめた CLI の版は 2.1.337。`probe_cli_spec.py` の plugin 名の試料に `claudecode` / `clau-de` / `claudeofficial` /
  `ccplugin-kit` を足し、仕様リファレンスの記述を合わせた

## 0.1.1

0.1.0 の再レビューで残った軽微な指摘 7 件を直した。

- 修正: `validate_all.py` が、読めない `plugins/` や、中の検索できないディレクトリで traceback を出していた。
  読めないものは飛ばして、marketplace の validate は走らせる
- 修正: `kit_common.load_json` が、入れ子が深すぎる JSON (RecursionError) と、読む権限が無いファイル (OSError) を
  ValueError にしていなかった。`new_plugin.py` / `validate_all.py` が traceback を出さず、理由を出して止まる
- 削除: どこからも呼ばれていない `kit_common.is_within` (書き込み先の判定は `resolve_within` に一本化済み)
- 文書: README の scaffold の段落が、`..` や絶対パスなら必ず止まるように読めた。実体が `--root` の外になるときだけ
  止まる、という実際の挙動に合わせた
- テスト整理 (挙動の変更なし): hook のテストの stdin を非 ASCII のまま送り、stdin の文字コードを固定した。
  「書き直せない marketplace.json では何も作る前に止まる」のエラー文を assert。壊れた入力で traceback を出さない
  テストを足した。権限を奪うテストは root で実行すると偽の失敗・空振りになるので skip する

## 0.1.0

初版。Claude Code の marketplace と plugin を作る側の支援をまとめた。

- Skill 6 本:
  - `scaffolding-plugins`: marketplace と plugin のひな形を作る (entry の追記込み)
  - `reviewing-marketplace-entries`: entry と plugin.json を仕様に照らしてレビューする
  - `validating-plugins`: marketplace と plugin をまとめて validate し、warning / error の意味と直し方を示す
  - `managing-plugin-installs`: scope・install・uninstall・チームへの共有・auto-update・削除後の cache
  - `verifying-plugin-hooks`: `--plugin-dir` と headless 起動で hook の実発火を確かめる
  - `checking-plugin-manifest-spec`: manifest のキー・version の置き場所・予約名・validate の出力の読み方。各項目に
    確かめた CLI の版 (2.1.332 / 2.1.333、2026-12-01) と根拠 (実測 / docs のみ) を付けた仕様リファレンス
- スクリプト 5 本 (`scripts/`、Python 3.11 以上の標準ライブラリのみ。対象の marketplace root は `--root` で受け、既定は cwd):
  - `new_marketplace.py` / `new_plugin.py`: ひな形の生成。名前の kebab-case と予約名 (marketplace 名は docs の一覧、
    plugin 名は validate が error / warning にする規則) を生成前に検査する。`--root` (marketplace は作るディレクトリ) の
    外には書かない (何かに触る前に書き込み先をすべて実体のパスにし、以降はそのパスだけを使う。外なら何も作らずに
    exit 1。root の内側を指す symlink はリンク先を更新する)。既に在る plugin のディレクトリ・ファイルには上書き
    しない。途中で失敗したら、その実行が作ったものだけを消して exit 1 (前から在ったディレクトリは消さない)。
    marketplace を作るときは親ディレクトリを作らない。作るディレクトリに symlink (リンク先が無いものも) を渡すと
    「既に在る」で止まる。既存の JSON (marketplace.json) の mode を保つ。marketplace.json を同じ値で書き直せない
    とき (`1e400` のような有限でない数) は、何も作らず元のファイルを変えずに exit 1
  - どのスクリプトも、JSON は通常のファイルのときだけ読む (FIFO などで止まらない)
  - `validate_all.py`: marketplace と、entry が指す plugin をまとめて validate する。entry の無い plugin ディレクトリと、
    手元に実体の無い source (github など) も報告する。`plugins` が配列でない・たどれない source (NUL を含むパス、
    symlink の循環) は traceback を出さずに「対象にしなかったもの」に書く
  - `list_plugins.py`: entry と plugin.json の要点の一覧。食い違いと壊れた entry を `!` で示す
  - `probe_cli_spec.py`: 試験用の marketplace を一時ディレクトリに作って validate にかけ、キーの受理・未知のキー・
    version の二重指定・予約名の扱いを出す (仕様リファレンスの記述を確かめ直すため)
- Hook (PostToolUse `Write|Edit`): `.claude-plugin/marketplace.json` / `plugin.json` を編集したあとに `claude plugin validate`
  をかけ、error / warning のときだけ `additionalContext` で伝える。block しない。毎回出る「Plugin directory checks」の塊
  (README / LICENSE / icon など、終了コードを変えない提出向けの検査) は落としてから判定する。`claude` が無い・時間切れ・
  想定外の例外のときは何も出さない。stdin / stdout は UTF-8 の bytes で読み書きする (非 UTF-8 のロケールでも通知が
  消えない)。`claude` は PATH の絶対パスの要素だけから探し、絶対パスで起動する (PATH に `.` や空の要素があっても、
  hook の cwd や編集された marketplace の中の `claude` を走らせない)。validate は `DISABLE_TELEMETRY=1` と `CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=1` を
  足した環境で起動する (ほかの環境変数は引き継ぐ。2.1.333 の観測で外への接続は 0 件、出力と exit code は付けない
  ときと同じ)。同梱スクリプトが起動する validate は利用者の環境のまま
