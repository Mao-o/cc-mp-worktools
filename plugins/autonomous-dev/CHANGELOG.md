# Changelog

## 0.2.2

- 同梱の `loopctl.py`: 外部コマンドに期限を付けた。`integrate` は `merge.lock` を持ったまま git と検査を流すので、どれかが終わらないと
  ロックが外れず、以後の `integrate` が BUSY (exit 6) を返し続けていた
  - `sh()` が `timeout` (秒) を受け、過ぎたら子を process group ごと止めて終了コード 124 で返す (`check` ありなら失敗で終える)。
    孫 process が pipe を持ったまま残って読み取りが終わらない形も止める
  - 既定: git 1 回あたり 300 秒 (`GIT_TIMEOUT`)、検査の unittest と script は 1 本あたり 1800 秒 (`CHECK_TIMEOUT`)。プロジェクトの suite に合わせて直す
  - 検査の期限切れは exit 4 (ログに TIMEOUT)、git の期限切れは exit 2。main への push の期限切れは届いたか分からないので、再試行せず exit 5。
    いずれもロックを外して終わるので、次の `integrate` は BUSY にならない
  - `ci-wait` の `gh run watch` は長さが決まらないので、期限を付けない
- `references/parallel-lane-loop.md`: BUSY が続くときの持ち主の探し方 (`lsof` でロックファイルを指す。書き込みで開いたロックも、
  読み取りで開き直したロックも pid が出る) と、持ち主が終わるのを待ってファイルを消さないことを書いた。外部コマンドの期限の節も足した。
  `loopctl.py` の BUSY の文は変えない (定常の動作なので、毎 tick の文に調べ方を出さない)
- テスト: 終わらない検査 (孫 process つき)・plugin の tests・push・worktree 作成・merge が期限で止まり、ロックが外れて次の `integrate` が通ることを見る

## 0.2.1

テスト整理 (挙動の変更なし)。製品コードは変えていない。

- 同梱の `loopctl.py` のテスト:
  - git の fixture (origin の bare リポジトリ + 1 commit を push した作業リポジトリ) を、テストごとではなく class ごとに 1 回だけ作り、
    各テストには写しを渡すようにした。ケース数と assert は変わらない
  - BUSY のテストから、ロックを外した後の統合の 4 行を削った (同じ経路は、ロックを持つ間の統合のテストと、残ったロックファイルの上で統合するテストが見る)
  - 外部のロック道具の名前がソースに無いことだけを見るテストを削った (外部の道具を呼ぶ形に戻す変更は、integrate のテストが落とす)
  - 足した検査: `cleanup --force` が merge 済みのレーンの branch も消すこと、integrate の成功で `merged` が記録されること
  - 足したテスト (どれも通らない経路だった): `cleanup` を `--force` なしで流したときの、未 merge・未 commit の worktree と shared checkout を消さない既定の動き、
    integrate の衝突 (exit 3)・main 取り込み後の検査の失敗 (exit 4)・main への push の 2 回の拒否 (exit 5)
  - exit 4 のテストは、検査の script を shared checkout からは消してから流す (検査を merge 結果ではなく shared checkout で回す形を通さない)
  - 環境への依存を外した: git の template が無くても exit 5 のテストが動く (origin の `hooks/` を自分で作る)。fixture の git は、外側の `GIT_*` の変数を引き継がない (外側の `GIT_DIR` が外の repo に commit を入れない)
- 開発モードの hook のテスト: 判定できない入力のときに careful として出すこと、相対の `cwd` を使わないこと (そのまま使う形も、プロセスの cwd に対して解決する形も) を見るようにした。
  壊れた入力のケースは、宣言の無い repo をプロセスの cwd にして流す (suite を流す repo の `開発モード:` の宣言で結果が変わらない)
- 後追いレビューの印のテスト: option の形の値 (`--all` など) を、git に渡す前に止めていることを、出力の文面で見るようにした
- 実装役のフィードバックの記録・集計のテスト: 置換されなかった `${...}` を含む絶対パスのデータ置き場を使わないことを見るようにした

## 0.2.0

慎重 / 大胆の開発モードの部品を、手元のグローバル設定から plugin に移した。**この版から hook が入る** (0.1.0 は Skill だけだった)。

- ワークフロー 3 本を同梱: `autonomous-dev:dev-fast` (実装だけを続けて流し、`careful: true` のチケットだけレビューする)、
  `autonomous-dev:dev-careful` (全チケットで 実装 → レビュー → 直し 1 回 → 再確認)、`autonomous-dev:review-sweep`
  (レビューなしで統合した範囲を後追いで読み、反証を通った指摘だけ返す。読むだけ)
- エージェント 2 つを同梱: `autonomous-dev:implementer` (実装役。sonnet・xhigh) と `autonomous-dev:reviewer` (レビュー役。opus・high、
  Read と Bash だけ)
- Skill `pacing-dev-workflows` (モードの読み方と宣言、ワークフローの引数、agent に当てる model / effort の目安、統合の手順、
  後追いレビューの印) と `improving-implementer-agent` (実装役のフィードバックの集計と、定義の改訂案の起票) を同梱
- hook を 3 つ足した:
  - SessionStart: プロジェクトの `開発モード:` の宣言を読み、結果 (fast / careful) と model / effort の目安の表を数行で出す。
    宣言が無い・値が読めない・fast と careful が混ざる、はすべて careful。`開発モード: 慎重` のような英字でない値や見出しの形の宣言も
    読めない値として数え (別のファイルの fast を通さない)、ファイルの先頭の BOM は外して読む
  - PreToolUse (Skill): `autonomous-dev:implementer` の中からの Skill 呼び出しだけを見て、公式ドキュメントを調べる 3 つ以外を止める。
    メインのセッションとほかのサブエージェントの呼び出しには何もしない
  - SubagentStop: `autonomous-dev:implementer` の報告から「implementer へのフィードバック」節を抜き出し、plugin のデータ置き場に
    1 実行 1 行で追記する。記録のファイルに読めない行 (書き込みの途中で切れた行など) があっても、以後の記録は止めない
  - 長い空白の行を含む `CLAUDE.md` や報告でも、hook は時間切れにならない
- 移植にあわせて直した点:
  - ワークフローが指すエージェントの種類名を、plugin の名前つき (`autonomous-dev:implementer` / `autonomous-dev:reviewer`) にした。
    素の名前だと、利用者やプロジェクトが持つ同じ名前の別の定義を拾う
  - 実装役の定義の frontmatter にあった hook を plugin の hook に移した (plugin のエージェントでは frontmatter の hook が読まれない)
  - フィードバックの記録が、構造化出力つきで呼ばれた実行 (ワークフローからの呼び出し) の報告も読むようにした。
    移す前は、この形の実行の報告を読めていなかった
  - ワークフローで実装役を起動できなかったとき (plugin を入れた直後で種類が見えていない、など) に、レーンが理由を残さずに
    落ちていたのを、理由を `not_done` に入れて止まるようにした
  - ワークフローの直し役・再確認・反証役が失敗したときに、レビューの指摘と直しの commit が返り値から消えていたのを、残して
    失敗したことを書くようにした (反証できなかった指摘は `unverified` に入る)
  - 同じ worktree を末尾の `/` の有無だけ違えて 2 つのレーンに渡すと通っていたのを止めた。`review-sweep` の `groups` の形も、
    何も流す前に検査する
  - `improving-implementer-agent` は、定義を直接書き換えるのをやめ、改訂案をその環境のトラッカーへ起票する形にした
    (起票先の探し方は `improving-relentlessly` の振り返りと同じ)。対応済みの項目の台帳は plugin のデータ置き場に置く
  - 特定の環境のパスと、この plugin の外にある rule・個人の Skill への参照を除いた

## 0.1.1

- 同梱の `loopctl.py`: integrate の排他を、pid を書いたロックファイルから `merge.lock` の `fcntl.flock` に替えた。pid のロックには次の壊れ方があった
  - 死んだ pid のロックを 2 つの integrate が同時に取り直すと、両方が取れることがあった
  - 空・中身の読めないロックファイルや、別の process に再利用された pid が残ると、BUSY (exit 6) を返し続けた。範囲外の数が書かれていると例外で止まった
- flock は process が終われば (kill を含む) OS が外すので、取り直しの手順を無くした。ファイルの中身は読まず、解放してもファイルは消さない。ロックファイルを開けないときと、flock が他の取り手以外の理由で失敗したときは、BUSY ではなくエラー (exit 2) で止まる
- 書けないロックファイル (別のユーザーが作った・0444) は読み取りで開いて flock を取る。解放してもファイルが残るので、一度別のユーザーで integrate を流しただけで、以後の integrate が毎回エラーで止まらないようにした。読み取りでも開けない・作れないときはエラー (exit 2) で止まる
- 写し済みの `loopctl.py` を差し替えるときは、integrate が動いていない間に行う。新版は旧版が書いた pid を読まないので、動いている旧版の integrate と重なる
- 0.1.0 の `loopctl.py` に戻すときは、`merge.lock` を消してから戻す。新版は解放してもファイルを残し、0.1.0 は中身の読めない (空の) ロックファイルを使用中と読んで BUSY を返し続ける
- 同梱のテストに、integrate が worktree を作ってから main へ push するまでロックを持ち続けること、BUSY のときは worktree・merge・push のどれもしないことの検査を足した
- docstring に、ロックはその checkout の `merge.lock` なので、別の clone から回す brain どうしは排他されないことを書いた
- fcntl の無い環境 (Windows) では、integrate はエラー (exit 2) で止まる。他のサブコマンドは動く。README に、integrate は macOS / Linux で使うことを書いた
- `references/parallel-lane-loop.md`: 統合ブランチの検査中のロックも、pid を書いたファイルではなく OS が持つロックにするよう書き直した。kill で外れるのはロックの fd を子 process に継がせないときに限ることも書いた

## 0.1.0

初版。手元のグローバル Skill として使っていた 2 つを plugin に移した。

- Skill `designing-autonomous-loops` (reference 4 件、ひな形のスクリプト 2 本) と `improving-relentlessly` (観点 6 件、手順書と状態ファイルのひな形) を同梱
- 移植にあわせて直した点:
  - `designing-autonomous-loops`: loop.md の必須要素を `references/unattended-run-checklist.md` に切り出し、項目に ID (`U1`〜`U14`) を振った。SKILL.md には見出しの表だけを残す
  - `improving-relentlessly`: 手順書のひな形が必須要素のどれをどこで満たすかと、欠けている点を `references/charter-conformance.md` に書いた。ひな形そのものは変えていない
  - `improving-relentlessly`: 振り返りが Skill のディレクトリを書き換えるのをやめた。数字の記録は plugin のデータ置き場に書き、Skill の改訂は案として起票する。起票先は固定せず、別リポジトリへ起票する仕組み (ソースが起票先として登録済みのときだけ)・ソースのリポジトリのトラッカー (利用者自身のものであるときだけ)・対象リポジトリのトラッカー・記録ファイルの順に候補にし、利用者に確かめる。作者のリポジトリの GitHub Issues は推奨にせず、いちばん下の候補にする
  - 特定の環境のパスと、この plugin の外にある rule・個人の Skill への参照を除いた (同じ marketplace の別 plugin の Skill は plugin 名つきで残した)
  - 同梱の `loopctl.py`: integrate の排他を pid のロックファイルにした (外部のツールに頼らず、kill で残ったロックは取り直す)。lane 名の検査、置き場所の検査、cleanup は記録したレーンの worktree だけ、`ci_pass` は ci-wait だけが書ける、を足した
  - 同梱の `test_inventory.py`: import の起点を cwd にし、結果の受け渡しを一時ディレクトリに移した
