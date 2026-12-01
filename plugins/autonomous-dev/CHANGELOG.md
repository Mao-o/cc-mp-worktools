# Changelog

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
