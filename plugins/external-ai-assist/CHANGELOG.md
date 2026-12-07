# Changelog

external-ai-assist の変更履歴。0.3.1 以前は CHANGELOG が無く、各節は git log
(38e07e3 / af82155 / d1443d5 / ce17aff / ae57f87 / 547ba0d / dac1957) から起こした。
plugin.json の `version` は pin として働く (bump しない限り既存ユーザーに届かない) ため、
version 据え置きで main に入った後続 commit はその version の節に併記している。

## 0.18.6

**修正 1 件 (`post-implementation-review`)、不要コードの削除 1 件、テストの前提の修正 1 件。patch bump。**

### 修正

- `post-implementation-review`: 全部失敗した Stop と `EXTERNAL_AI_POST_REVIEW_MIN_LINES` で見送った Stop が、pending を claim 順と逆に戻していた。`MAX_REVIEW_PATHS=2` で a.py / b.py / c.py を編集すると、pending が `c.py, a.py, b.py` になっていた。上限超過分 (carried) を `restore_claim` より先に積んでいたため、`restore_claim` の `setdefault` で送ったパスが末尾に付いた。2 か所とも、送ったパスと carried を claim 順に並べて 1 回の `restore_claim` で戻す形にした (成功の経路と同じ `a.py, b.py, c.py` の順)。claim を外す書き込みと pending へ戻す書き込みを分けないので、その間で kill されて繰り越しが消えることもない。次の Stop で送るファイルの顔ぶれが入れ替わるだけで、データの欠損や繰り越しの取りこぼしは無かった

### 削除

- `_common/subproc.py`: `run_for_output` を削除した。0.12.0 以降、本番のどこからも呼ばれていなかった (呼び出し 0 件を grep で確認)。専用のテスト 4 件 (`TestRunForOutput`) も削除し、`cli_available` のテストは `TestCliAvailable` に残した。この関数が使われている前提で古くなっていた docstring 3 箇所 (`backends/base.py`・`cursorcli.py`・`exitplan-review/codex.py`) を、現在の経路 (`backends` 経由の `subproc.run_captured`) に合わせて直した

### テスト

- `post-implementation-review/tests/test_stop_flow.py`: 全失敗・MIN_LINES 見送りの 2 経路について、上限超過の繰り越しがあるときに claim 順を保つことを確かめるテストを足した (順序の逆転はこの 2 件が検出する)。既存の `test_cursor_failure_keeps_deferred_and_submitted_pending` も `sorted()` をやめて順序つきの比較にした (このテストは 2 ファイルとも送る形で carried が無いので、逆転はこのテストでは起きない)。全失敗・MIN_LINES 見送りの Stop が state のどの書き込みの直後に kill されても、claim したパスが pending か in-flight に残ることを確かめるテスト (`TestFailedStopSurvivesKill`) も足した
- `post-implementation-review/tests/test_gitscan.py::TestWorktreeRoot::test_outside_repo_returns_none` と `exitplan-review/tests/test_cwd_flow.py::test_outside_git_repo_falls_back_to_none`: `TMPDIR` が git repo の中にあると、git が一時ディレクトリの親へ辿って repo を見つけ、「repo の外」の前提が崩れて落ちていた。一時ディレクトリを `GIT_CEILING_DIRECTORIES` に指定して、それより上を探させないようにした

## 0.18.5

**テスト整理 (挙動の変更なし)。`explore-parallel` の suite の待ち時間を縮めた (約 11.4 秒 → 約 7.6 秒)。製品のコードは変えていない。patch bump。**

### テスト

- `tests/test_orphan_gc.py`: 「送っていない」ことを確かめる待ちの窓 `_SETTLE_SEC` を 0.3 秒 → 0.1 秒、孤児 GC の TTL を 0.2 秒 → 0.05 秒に縮めた。停止処理は同期なので、撃っていれば呼び出しから戻った時点で相手は死んでいる。窓が要るのは「送るだけで待たずに戻る」形の変異だけで、その 2 個を含む窓でしか拾えない変異 4 個を流して確かめた
- `tests/test_orphan_gc.py` / `tests/test_early_returns.py`: post の `TIMEOUT_SEC` のパッチ値を 0.2 秒 → 0.1 秒にした
- `tests/_testutil.py`: 偽 CLI の実行ファイルを 1 本の共有 launcher にまとめ、本文は symlink の隣の `.<name>.body` を `source` で読む形にした (`#!/bin/bash` で始まらない本文は `install()` が ValueError にする)。macOS は新しく書いた実行ファイルの初回 exec に約 0.2 秒かかるが、`source` で読むだけのファイルにはかからない。`$0` と `ps` に出る argv は従来と同じ
- テスト 81 件・assert 呼び出し 213 件・subTest 2 箇所は前後で同じ (AST で数えた)。テストは消していない
- 変異 135 個を前後で流し (3 並列、対照各 2 回とも green)、殺した 110 個・生き残り 25 個とその顔ぶれは同じで、verdict が変わった変異は 0。件数が揺れた 2 個 (開始時刻の照合から許容ずれ `_START_SKEW_SEC` を外す変異と、それを 0 にする変異) は `ps` の etime が秒単位に切り捨てられることによる確率的な変異で、前後それぞれ 3 回流しても 3〜5 件の範囲で揺れ、どちらの木でも殺される
- 3 並列の負荷下で suite を 137 回流し、変異で説明できない失敗は 0

## 0.18.4

**テスト整理 (挙動の変更なし)。`post-implementation-review` のテストの時間を縮め、重複 12 件を削除した。製品のコードは変えていない。patch bump。**

### テスト

- `tests/_testutil.py` の `load_entry`: `__main__.py` (約 160 KB) の code object をプロセスで 1 回だけ作り、module はテストごとに新しく作って実行する。bytecode の cache を書かない設定 (`PYTHONDONTWRITEBYTECODE=1`) で流すと、setUp のたびに compile し直していた。覚えるのは不変の code object だけで、関数・既定引数・module 変数の状態はテスト間で共有しない。毎回 compile し直して比べる検証版 (code object の `==` と入れ子の code の名前・バイト列・行表・定数の比較、関数の globals が新しい module の dict であること、`mock.patch` した定数が別の module に漏れないこと) で suite を流し、443 回の呼び出しすべてで一致した (実名の 1 件を戻す前の suite で)
- `tests/test_claimed_name_carry.py`: 出口 6 つ × 配置の直積から、claim の名前が実体名と同じになる配置 (実名の対照・hard link) の 11 件を削除した。この 11 件が殺していた変異 (上限超過の繰り越しを pending に戻さない・claim した名前が実体名と同じパスを落とす) は、別名の配置の行と `test_stop_flow` などが殺す。時間予算で繰り越した実名のパスを pending に戻さない変異はほかに殺すテストが無いので、実名の配置を時間予算の出口の 1 件 (`test_deferred_time__real`) だけ残した。出口ごとの写し戻しの変異は元から別名の配置だけが殺しており、消した行は殺していない。module docstring の配置の列挙も直した
- `tests/test_gitscan.py`: `TestToRelativeCaseOnlyAlias.test_file_and_directory_parts` を削除した (本体もクラスも `test_untracked_alias_uses_the_disk_spelling` と同じ完全な重複)
- 実行は 648 件 → 636 件 (−12)、テストメソッドの定義は 605 → 604、assert 呼び出しは 1467 → 1466 (AST で数えた。内側の `def test` を含む。直積の行は `setattr` で作るので定義の数には出ない)。suite の実時間は約 60 秒 → 約 56 秒 (同じ機械で 3 回ずつ)
- 削除の前後で同じ変異 16 個を流し、落ちる件数が削除した分を除いて一致することを確かめた。claim した名前が実体名と同じパスを落とす変異は、6 つの出口に分けた変異をそれぞれ流し、どの出口でも残りのテストが assertion で殺すことを確かめた

## 0.18.3

**`post-implementation-review` の「応答の途中のレビュー」を既定オフで確定した決定を `CLAUDE.md` に残した。ドキュメントのみの変更 (挙動の変更なし) で、patch bump。**

### ドキュメント

- `hooks/post-implementation-review/CLAUDE.md` の「応答の途中のレビュー」節の有効化の行から「オンにするかは方針判断として残す」を外し、既定オフで確定したこと (使いたい人が `EXTERNAL_AI_POST_REVIEW_MIDTURN=1` で有効にする) と、その根拠 (外部 AI CLI の起動回数が増えること、`asyncRewake` の実挙動が実機で未検証なこと) を書いた。既定オンを再検討するときは、nested claude での `asyncRewake` の検証が前提になる
- 「残りうる条件」の「実機でも未確認」の記述 (`asyncRewake` を解さない古い CLI、サブエージェント内で発火したときの起床先) は、検証していないのでそのまま残した
- コード・`hooks.json`・テストは変えていない

## 0.18.2

**`post-implementation-review` で、大文字小文字だけが違う名前で編集したファイルを、Stop も commit レビューも送らずに誤った理由を通知していたのを直した。**

### 修正

- 大文字小文字を区別しない FS (macOS の既定) で、実体と大文字小文字だけが違う名前 (実体は `b.py`、Write / Edit のパスは `B.py`) で編集すると、作業ツリー相対のパスが `B.py` のまま literal pathspec で git に渡り、index の `b.py` に当たらなかった。Stop は「差分が空で取得できませんでした (commit 済みの可能性)」と誤った理由を通知し、commit レビューはファイル名だけを通知して、内容は一度もレビューされなかった (送らない側の失敗で、他の内容を送る漏れではない)。作業ツリー相対にするとき、書かれた綴りとディスク上の綴りが大文字小文字だけ違えば、**index にある方**を git に渡すようにした (0.18.1 の「既知の限界」の解消)
  - 書かれた綴りが index にあれば書かれた綴り (0.18.1 までと同じ値)。無ければディスク上の綴り (untracked のときも、`ls-files --others` が返すディスク上の綴り)。git を通さずに大文字小文字だけ rename したファイル (index は `mod.py`、ディスクは `Mod.py`) を index の綴りで書いた場合も、0.18.1 までどおり index の綴りで取れる
  - index に大文字小文字違いの 2 entry がある repo でも、書かれた綴りの方だけを渡す (大文字小文字を無視する pathspec は使わず、送る範囲を広げない)
  - index を引くのは綴りが食い違ったときだけ (`git ls-files` 1 回)。git が失敗したら書かれた綴り (0.18.1 までと同じ)
  - ディスク上の綴りは `_common/physpath.py` で求める。ディレクトリ部分は macOS の `F_GETPATH`、末尾の名前はディレクトリの一覧から「畳むと同じ名前」かつ「同じ inode」の項目が 1 つのときにその綴り。hard link の別の名前 (同じ inode で綴りが違う名前) には化けない。揃えられないとき (`F_GETPATH` の無い OS、存在しないパス、一覧の読めないディレクトリ、大文字小文字と正規化以外で違う答え) は realpath の結果。大文字小文字を区別する FS では結果は変わらない
  - **Unicode の正規化形 (NFC / NFD) は書かれた形のまま残す**。ディスク上が NFD の名前 (Finder で作ったディレクトリなど) でも、git は `core.precomposeunicode` で index に NFC を持ち、`cat-file --batch` の stdin と編集記録の照合は precompose されない。NFC で書いたパスをディスク上の NFD に揃えると 0.18.1 で送れていた commit レビューが「記録が無い」で送らなくなる (マージ前レビューの指摘)
  - 作業ツリーの root を大文字小文字だけ違う綴りで書いたパスも作業ツリー内として扱い、除外判定に渡す書かれたままの名前 (lexical 名) も同じ同定で残す。symlink の別名は両方の綴りから作る (symlink の target はディスク上の綴りなので、書かれた綴りからは別名に届かないことがある)
  - **否定 glob (`!glob`) を当てる名前は 0.18.1 と同じものに限る**。否定 glob は判定に渡す名前のどれか 1 つに当たれば除外を解除するので、除外のために名前 (ディスク上の綴り、その綴りの symlink の別名) を足すと、そのぶん送る範囲も広がる。たとえば `secrets/a.txt` とリンク文字列だけ大文字の symlink `public -> SECRETS`、`EXTERNAL_AI_POST_REVIEW_EXCLUDE="secrets/**,!public/**"` で、ディスク上の綴りの target から別名 `public/a.txt` ができ、0.18.1 が除外していた `secrets/a.txt` を送るようになっていた (マージ前レビューの指摘)。除外は広げた名前で判定し、否定 glob は書かれた綴りの相対パス・realpath で root を同定した lexical 名・realpath の target から作った symlink の別名にだけ当てる。0.18.1 で除外していたファイルを送ることはない
  - 塊の途中で kill されたレビューの回収で、返った塊のパスを claim したときの名前と突き合わせる比較は、書かれた綴りとディスク上の綴りの両方で行う (どちらで claim したファイルの返った塊も送り直さない)
  - ディレクトリの一覧は (パス, inode, mtime) をキーに memo する (5000 項目のディレクトリで 1 件ごとに一覧を読み直すと約 100 倍遅かった)

### テスト

- `tests/test_claimed_name_carry.py`: 0.18.1 で現状の挙動を固定していた `TestCaseOnlyAlias` を「Stop も commit レビューも内容を送る」に書き換え (2 件)、pending に戻す出口 6 つの直積に大文字小文字だけ違う名前の配置を足した (6 件)。`TestSpellingsThatGitKeepsAsWritten` (5 件): ディスク上が NFD のディレクトリ・ファイル名を NFC で書いた commit レビューと Stop、git を通さずに rename したファイルを index の綴りで書いた commit レビューと Stop
- `hooks/_common/tests/test_physpath.py` (24 件): 実名・symlink (対象と親)・hard link・存在しないパス・大文字小文字の別名 (ファイル名・ディレクトリ・hard link の別名)・正規化形を保つこと (ファイル名・ディレクトリ・大文字小文字と同時)・読めないディレクトリ・`F_GETPATH` の失敗と食い違う答え・一覧の memo (読み直さない・rename で読み直す・上限)
- `tests/test_gitscan.py` (13 件)・`tests/test_review_set.py` (6 件)・`tests/test_interrupted_chunks.py` (2 件)・`tests/test_exclusion.py` (1 件): 作業ツリー相対・root の綴り違い・index の綴りの選択 (rename 後・2 entry・git の失敗・untracked・綴りが同じなら git を呼ばない)・両方の綴りの symlink 別名による除外・kill 後の回収・否定 glob を当てる名前 (リンク文字列だけ大文字の symlink で除外を解除しない / ディスクと同じ綴りのリンクでは 0.18.1 どおり解除する / root を別の綴りで書いた claim の書かれた名前)・symlink の 2 通りの target
- 変えた箇所ごとに元に戻す変異を流し、等価なもの (書いた名前と同じ形の近道・root は git がディスク上の綴りで返す) を除いて assertion の失敗で落ちることを確かめた

## 0.18.1

**`post-implementation-review` で、symlink を通る名前で編集したファイルを Stop が送らずに繰り越したとき、その内容がどこにも送られなくなっていたのを直した。**

### 修正

- Write / Edit のパスが symlink を通る名前 (作業ツリーの中の `link -> real`、または作業ツリーの祖先が symlink: 別ボリュームに置いた作業ディレクトリ、macOS の `/tmp -> /private/tmp` など) のとき、Stop が pending に戻すパスが実体名になっていた。内容指紋のキーは編集時の名前のままなので、指紋が消えるか引けなくなり、そのファイルを書き換えずに commit すると commit レビューは「ツールが最後に書いた内容と一致しない」としてファイル名だけを通知し、次の Stop は「差分が空で取得できませんでした」と通知して、内容は一度もレビューされなかった。対象の経路は、1 回の Stop の待ち時間の上限で送れなかった塊、結果を返さなかった塊、全部の塊の失敗、パス数の上限 (`MAX_REVIEW_PATHS`) と diff 収集の時間予算による繰り越し、`EXTERNAL_AI_POST_REVIEW_MIN_LINES` による見送り。pending に戻すときは claim したときの名前に写し戻すようにした (同じ実体を複数の名前で claim していれば全部を戻す)

### 既知の限界

- 大文字小文字だけが違う名前 (大文字小文字を区別しない FS で `B.py` と書いたが実体は `b.py`) で編集したファイルは、繰り越しとは関係なく、Stop も commit レビューも内容を送らずファイル名だけを通知する (symlink の解決では大文字小文字が正規化されないため)。送信範囲が広がる側の失敗ではないので今回は直さず、挙動をテストで固定した

### テスト

- `tests/test_claimed_name_carry.py` (27 件追加): pending に戻す出口 6 つ × 配置 4 形 (実名の対照 / 作業ツリーの中の symlink / 祖先の symlink / hard link) で、繰り越したファイルが編集時の名前で pending と指紋に残り、書き換えずに commit すると commit レビューが内容を送ること。大文字小文字だけ違う名前の現状の挙動。写し戻しの単体 (別名を全部戻す・知らないパスはそのまま)
- 変えた箇所ごとに元に戻す変異 8 件を流し、8 件とも assertion の失敗で落ちる

## 0.18.0

**`post-implementation-review` の差分の取得を `.git/index` を書かない git の呼び方 (plumbing) に替え、応答の途中のレビューの「実行中」の印を、印を立てた hook が居なくなった時点で失効させるようにした。差分の本文が利用者の porcelain 向けの設定 (textconv など) を読まなくなるので minor bump。**

### 修正

- 差分の取得に使っていた porcelain の `git diff` は、作業ツリーと比べると、stat 情報だけが変わったファイル (同じ内容での書き戻しや `touch`) があるとき index を書き直す (`GIT_OPTIONAL_LOCKS=0` を付けても書く。git 2.50.1 で実測)。応答の途中のレビューは背景で Claude 自身の `git add` / `git commit` と並行して走るので、`index.lock` でぶつかって Claude の commit が落ちうる (並行する別セッションでも同じ)。差分は `git diff-index` / `git diff-tree` で取るようにし、`git status` には `GIT_OPTIONAL_LOCKS=0` を付けて stat の書き戻しを止めた。この hook の git はもう index を書かない
- 「作業ツリーが基準と違うパス」の判定 (commit レビューの部分 commit の判定と、レビュー後の pending の整理) は `--numstat` で取る。plumbing の `--name-only` は stat だけが変わったファイルも「変更あり」に挙げるため
- 応答の途中のレビューの印は、印を立てた hook のプロセスが居ないと言い切れれば (in-flight の claim と同じ判定) すぐ失効する。0.17.0 までは背景の hook が kill されると印が 30 分 (`MIDTURN_STALE_SEC`) 残り、その間にロックを取れなかった Stop が「残りの変更はそのレビューの後に続けて送ります」と通知しても、誰も引き継がなかった。pid を読めない印と、生死を言い切れない pid の印は、従来どおり時間だけで失効する

### 変わる出力

- 既定の設定では、差分の本文も変更パスの集合も変わらない。この repo の clone で、stat だけの変更・内容の変更・mode の変更・バイナリ・削除・新規のファイル 202 件の差分、94 commit (rename 168 件を含む) の変更パスと 972 組の差分を旧版と比べ、すべて一致した
- 利用者が porcelain 向けの設定 (`diff.noprefix` / `diff.mnemonicPrefix` / `diff.srcPrefix` / `diff.dstPrefix` / `diff.context` / `diff.interHunkContext` / textconv / `diff.external` / `diff.renames`) を持っている場合、それらは差分の本文に効かなくなる。textconv を通さないので、レビュアーには変換前の本文が渡る。新規ファイル (`git diff --no-index`) は plumbing の版が無いので、本文を変える設定をオプションで打ち消し、commit 後の差分と同じ本文にしている (commit レビューは本文の hash で「Stop がレビュー済み」を判定するため、書式がずれると同じ内容を 2 回送る)
- HEAD の無い repo では、1 ファイルごとに空ツリーの解決 (git 1 回) が増える。Stop の git の最悪時間は 59 秒から 61 秒になる (hook の timeout には収まる)

### テスト

- `tests/test_gitscan.py` (11 件追加): 全部の走査の前後で `.git/index` の mtime と中身が変わらないこと (porcelain なら書く repo の形であることの陽性対照つき)、stat だけ・内容・mode・バイナリ・削除の各ファイルの差分が porcelain と 1 バイトも同じこと、変更パスの集合が stat だけの変更を落とすこと (tab と空白を含む名前も)、rename・subtree・`diff.renames=false` の変更パス、HEAD の無い repo、Stop の本文と commit 後の本文が porcelain の設定 8 通りで一致すること
- `tests/test_midturn_flow.py` (5 件追加): 別プロセスで印を立て、生きている間の Stop は引き継ぎを通知し、kill した後の Stop は通知せず依頼も書かないこと。印が残っていても持ち主が居なければ Stop が再試行で自分でレビューすること。居ない持ち主の印が生きた印を隠さず掃除されること。run id からの pid の読み方と、読めない・言い切れない pid の印は時間だけで失効すること
- 変えた箇所ごとに元に戻す変異 21 件を流し、19 件が assertion の失敗で落ちる。残る 2 件は等価変異 (`diff-tree -p` は `-r` を含意する / `begin_midturn` の pid の取り方は本番では同じ値)

## 0.17.0

**`post-implementation-review` で、塊ごとの送信の途中で止まったレビューの結果を捨てないようにし、応答の途中のレビューが引き継いだ残りを送っている間に来た Stop の依頼を取りこぼさないようにした。kill されたレビューの回収の仕方が変わる (TTL を待たない) ので minor bump。**

### 修正

- Stop が塊を順に送っている途中で次の発言をすると hook ごと止まり、それまでに返ってきた塊の結果 (hash の記録と指摘) も捨てられていた。claim は in-flight の TTL (900 秒) が過ぎるまで pending に戻らないので、送り直しは約 15 分後だった。塊が返るたびにその塊の hash と指摘を in-flight の entry に退避し、後続のレビュー (Stop / 応答の途中) が自分の結果を出す直前に、退避した指摘を足して返すようにした。hash はその時点で初めて記録する (配る前に記録すると、返していない指摘の塊をレビュー済みにしてしまう)。返った塊は送り直さない
- claim に、claim した hook のプロセス id を記録するようにした。後続の claim は、そのプロセスがもう居ないと言い切れるとき (`ProcessLookupError`) は TTL を待たずに回収し、残りの塊を次の Stop で送り直す。言い切れないとき (権限が無い・pid の無い 0.16.x までの entry) は従来どおり TTL で回収する
- 回収した後に同じファイルが書き換えられてレビューされたときは、退避していた古い hash で上書きしない。回収は 1 つの claim につき 1 回だけ行う
- 回収で「返った塊のパス」を見分けるときは、symlink を解いた実体名で比べる。編集したパスが symlink 経由の名前 (作業ツリーの別名) だと、実体名で記録される塊の hash と名前が合わず、返った塊を送り直して指摘が 2 回届いていた。回収した塊のパスは編集時の名前のまま残し、配った後にそのパスの内容指紋も消す
- 既知の窓: hook が SIGKILL されたとき cursor の子プロセスは孤児として残りうる。0.16.x までは TTL (900 秒) が子プロセスの最長 600 秒を超えていたので送り直しは子プロセスの後だったが、0.17.0 は pid で即座に回収するので、生き残った子プロセスと同じ塊を並行して外部に送りうる (重複の課金と一時的な二重起動。データの欠損はない)
- 一緒に返す退避分の指摘は、後続のレビューの 2 回目以降の送信の指摘の上限の判定に足す
- 応答の途中のレビューが Stop から引き継いだ残りを送っている間 (2 回目のロック区間) に Stop が来ると、Stop は引き継ぎの依頼を書いて「続けて送ります」と通知するが、依頼はもう誰にも読まれずに残っていた (次の応答の途中のレビューが閾値を無視して 1 回余分に走るか、次の Stop まで残りが残った)。引き継いだ分を送り終えてロックを放した後にも依頼を読み直し、依頼が無くなるまで続けて送るようにした。もう 1 回送ると背景の hook の timeout に掛かりうるときは送らず、依頼を書き戻して次のレビューに回し、次の Stop で通知する

### テスト

- `tests/test_interrupted_chunks.py` (新規、24 件): symlink 経由の名前で claim したパスの返った塊を送り直さず、その指紋も消えること。2 塊目の送信中に kill したとき 1 塊目の指摘が次の Stop で届き、1 塊目は再送されず 2 塊目はすぐ送り直されること。退避の直前・直後、回収の直後、配る前の後続のレビューの kill、全部の塊が返った後の kill、後続のレビューの例外、生きている claim の主、pid の無い旧形式、再編集したファイルの hash、block mode、指摘の上限、応答の途中のレビューが配ること、pid の判定の表
- `tests/test_midturn_flow.py` (4 件追加): 引き継いだ分の送信中に来た 2 回目の Stop の依頼を同じ実行が送り切ること、最後の読み出しの直後に来た Stop が自分で見ること、時間の上限で依頼を書き戻すこと、時間の判定の境界。hooks.json の timeout と定数・印の失効の突き合わせを足した

## 0.16.1

**応答の途中のレビューが同じセッションで 2 本並列に走ったときの Stop の取りこぼしを直し、テストの陽性対照が外側の repo に書き込まないようにした。挙動の修正とテストの修正のみで、patch bump。**

### 修正

- 応答の途中のレビューの「実行中」の印を、時刻 1 つから実行ごとの id に変えた (state の `midturn_runs`)。同じセッションで閾値以上の応答の途中のレビューが 2 本並列に走り、ロックを取れなかった方が先に終わると、その方が印を下ろして、ロックを持つ方がまだレビュー中でも Stop が「別セッションがレビュー中」として黙って skip していた (残りの差分は次の応答の終わりまで残った)。各実行は自分の id の印だけを下ろし、1 本でも残っていれば Stop は引き継ぎに入る。失効 (`MIDTURN_STALE_SEC`) は実行ごとに見る。`CLAUDE.md` の「残りうる条件」から、この条件を外した
- テスト (`test_hermetic_env.py`) の陽性対照 (`test_a_commit_that_stops_nothing_spawns_maintenance`) が、git の init / config / add / commit を env なしで起動していた。床の `isolate_git_config` が外側の `GIT_DIR` などを外し損ねる退行があると、hook の中から suite を流したときに外側の repo へ commit が書かれた。起動する git の env から `OUTER_LEAKS` を外すようにした

### テスト

- 並列の 2 本 (ロックを取れなかった方が先に終わる) の後に Stop が来たとき、Stop が引き継ぎに入り、ロックを持つ側が残り (後から足した分を含む) を送り切ることを固定した。印を下ろす前後に別の実行が挟まる場合と、印の単体 (自分の id だけを下ろす・知らない id は何もしない・失効した印は掃除される・壊れた欄は無視) も固定した
- 陽性対照が外側の repo に書かないことを、外側の `.git` のファイル単位の前後比較で固定した (refs の数だけだと、`GIT_COMMON_DIR` / `GIT_OBJECT_DIRECTORY` が objects にだけ書く漏れを見落とす)。`OUTER_LEAKS` の 16 個を全部足した回と、1 つずつ足した回で流すので、除外から 1 要素が抜けた退行はその要素の回で落ちる

## 0.16.0

**`post-implementation-review` に応答の途中のレビューを足した (既定オフ)。`EXTERNAL_AI_POST_REVIEW_MIDTURN=1` にすると、pending の diff が閾値 (既定 40000 バイト) を超えた時点で、応答の終わりを待たずにその分を背景でレビューに出す。hook の登録が増える機能追加なので minor bump。**

### 症状

1 回の応答の中で大量に書くと、Stop 1 回に差分が溜まる。通常の依頼 1 件に対する 1 回の応答で 23 ファイル・約 172 KB を書き、その間 Stop が一度も来なかった実例がある。0.14.0 で 1 回の Stop の中で塊ごとに送るようにした分、Stop の待ち時間は最大約 10 分に伸び、待っている間に次の発言をすると途中で止まる。

### 変更

- `PostToolUse(Write|Edit|NotebookEdit|Bash)` に背景の hook (`--phase mid-turn`、`asyncRewake`) を足した。オフのときは設定を読んで即終了し、state も git も触らない
- オンのときは、まずロックを取らずに「今 Stop が来たら送る diff」の合計を測る (読み取りだけ。除外・レビュー済みの分・空の diff は数えない)。閾値以上のときだけ Stop と同じ作業ツリー単位のロックを非ブロッキングで取り、その下で測り直してから Stop と同じ claim と送信の経路でレビューに出す。送る範囲は Stop と同じで、変わるのは送る時刻だけ
- 指摘があれば exit 2 + stderr (レビュー本文だけ) で Claude を起こして渡す。応答がもう終わっていても届く (`async` は次の会話ターンまで配らないので採らなかった)。指摘なしなら何も返さない
- 背景の hook の通知は利用者に表示されないので、所要時間・除外・繰り越しの要約は次の Stop の `systemMessage` に「応答の途中のレビュー: …」として出す
- 応答の途中のレビューが走っている間に Stop が来たら、Stop は待たずに通知だけを出し、応答の途中のレビューが終わり次第、残りの pending を続けて送る (閾値に関係なく)。「実行中」の印はロックを取りに行く前に立て、引き継ぎを読み終えた後に下ろす。Stop はロックを取れず印も無いときは、依頼を書かずにもう 1 回だけ試す。同じセッションの中では、どちらが先にロックを手放しても、ロックを取れた側が残りを見る。ロックを別のセッションが握っていた場合などに残りが次の応答まで残る条件は `CLAUDE.md` の「Stop との引き継ぎ」に書いた
- `EXTERNAL_AI_POST_REVIEW_MIDTURN_BYTES` で閾値を変えられる。`0` や不正な値は既定に倒す
- オフのときの Stop の出力は 0.15.1 と同じ

### 既知の制約

- `claude -p` では終了時に背景の hook が kill される (claim は in-flight の TTL 後に回収される)
- `asyncRewake` を解さない古い CLI で背景にならない場合、閾値を超えた編集のツール結果がレビューの間待たされる (対応版数は実機で未確認)
- 閾値を超えた応答の途中のレビューがロックを握っている間の Bash の commit レビューは、他のセッションのレビュー中と同じく見送る (閾値未満の計測はロックを取らない)
- 背景の `git diff` が index を更新するときに、同じ時刻に Claude が打つ `git add` / `git commit` と `index.lock` でぶつかることがある
- `asyncRewake` を解さない CLI では、オフのときも Write / Edit / Bash のたびに python の起動 (設定を読むだけ) が挟まりうる

### テスト

- `tests/test_midturn_flow.py` (新規、39 件): 既定オフ、`EXTERNAL_AI_POST_REVIEW=0` が優先すること、閾値の境界と既定への倒し方、除外・レビュー済み・他セッションの分を数えないこと、cooldown、exit 2 と stderr の中身、例外のときも預かった log を出すこと、block mode、失敗時の復元、次の Stop への要約、ロックを握られているときの見送り、閾値未満の計測がロックを握らないこと、ロックの下での測り直し、Stop との引き継ぎ (並走しないこと・再試行で取れた側が見ること・古い依頼で余分に走らないこと・印とロックの間の 2 つの窓・引き継ぎ中も印が立っていること)、hooks.json の登録形と timeout
- 変えた箇所ごとに元に戻す変異 35 件を流し、34 件が assertion の失敗で落ちる。残る 1 件 (通知の保持数の切り詰め) は読み出しのたびに同じ切り詰めがかかる等価変異。マージ前レビューの指摘で直した箇所 (計測とロックの順序・印の立て下ろし・Stop の再試行・例外時の log) にはさらに 12 件を流し、すべて assertion の失敗で落ちる

## 0.15.1

**テスト整理 (挙動の変更なし)。`post-implementation-review` の suite の重複・包含を整理し、何も固定していなかったテスト 6 件を強くした (patch bump)。** 製品コード・`hooks.json`・README は変えていない。

- 削除 (4 件): 同じ経路を同じ assert で固定する別のテストが残るものだけを消した。消すテストが殺していた変異は、残りのテストがすべて殺すことを使い捨てのコピーで確かめた
  - `test_all_sources_fail_returns_none` (`test_subprocess_not_on_path_returns_none` と本体が同一。docstring の 1 文は残す側へ移した)
  - `test_pull_bringing_foreign_commit_is_reported` (pull / merge 固有の分岐は無く、同じクラスの `test_same_turn_commit_is_reported_not_reviewed` が同じ経路と同じ 5 項目を固定する。専用の補助 2 つも消し、クラスの docstring の参照を直した)
  - `test_review_header_names_the_backend_that_answered` (最後の assert は `assertBlocked()` が既に見ている)
  - `test_ttl_exceeds_cursor_timeout` (`test_state` の `test_ttl_derives_from_cursor_timeout_ceiling` が同じ比較を含み、さらに上限も見る)
- 統合 (4 件 → 1 件・5 ケース): `TestMinLines` にあった `_count_changed_lines` の数え方のテスト 4 件を、git の repo を作らない表駆動 + subTest の `TestCountChangedLines` にまとめた。元のテスト名はケースのラベルとして残した
- 強化 (6 件): CLAUDE.md の表で W2 / W3 / parse の検査の担当とされているのに、その層を外しても落ちなかったテストを、その層だけが出す観測点で固定した。強化前のテストでは、下の変異が生き残ることを確かめてある
  - `TestNonCommitReflogLines` の 4 件 (pull / merge / cherry-pick / revert): 「commit 以外の ref 操作」の通知を assert する。窓の中に正規の編集が無いので、W2 を外しても記録の無いパスの検査が同じ「送らない」結果を出していた
  - `TestChainedWindow.test_forged_second_line_sends_nothing`: 通知にパス名が出ないことを assert する。W3 を外すと内容指紋の不一致の通知に出る
  - `TestFailClosed.test_unparsable_line_sends_nothing`: ゴミ行を正規の行の後ろに置く。先頭に置くと次の正規の行が連鎖の検査で落ち、parse の検査を測れていなかった
- 例外が呼び出し側へ漏れる退行 (`_claude_code_version` の `OSError`、読めない reflog の窓) を、ERROR ではなく assertion の FAIL で落とすようにした
- `test_shortened_reflog_sends_nothing` の docstring を実態に合わせた。バイト長の検査を外しても空読みの検査が同じく fail-closed にするので、この検査単独は送信でも通知でも区別できない (等価変異)。テストは残す

### 確認

- 変異 35 件を、使い捨てのコピーで 1 件ずつ流した。削除したテストが殺していた 13 件 (version 検出の 2 / Stop の通知の 4 / 表示名の 2 / TTL の 2 / 行数の 3) は、残りのテストが assertion の失敗で落とす。強化した 6 件に対する 10 件 (4 件のテストそれぞれで W2 を外す・commit 以外の接頭辞を commit 扱いにする、W3 を外す、parse できない行を読み飛ばす) は、強化前の版では生き残り、強化後は assertion の失敗で落ちる。残りの 3 件 (混在窓の W2 / merge の接頭辞、conflict 解決後の merge) は強化の前後で落ちる
- 内部バックログで未検証だった変異のうち、読めない reflog の例外と、P2 + P3' / P2 + P3' + P6 / P3' + P6 を同時に外す 3 件は assertion の失敗で落ちる (最後の 2 件は 17 件・11 件)。P2 単独、短くなった reflog の検査、読めない reflog を「無い」扱いにする変異、pre のスナップショット欠落と post の `BASH_TRACKING` の検査を外す変異の 5 件は、送信の有無では区別できない等価変異で、どのテストも落とさない (設計どおり)
- 件数は 500 → 493 件

## 0.15.0

**`post-implementation-review` の Stop が、`/goal` の継続中の Stop もレビューするようにした。0.14.0 までは `stop_hook_active` が true の Stop を一律に skip していたため、`/goal` の 2 ターン目以降はゴールが片付くまで 1 回もレビューされなかった。レビューが走る Stop が増える挙動変更なので minor bump。**

### 症状

`/goal` は session スコープの Stop hook で、条件が未達のたびにターンを継続させる。nested `claude -p "/goal ..."` (CLI 2.1.306) で Stop の payload を記録すると、1 ターン目だけ `stop_hook_active: false`、2 ターン目以降はすべて `true` だった。この hook は true を「自分が継続させた後の Stop」とみなして skip していたので、ゴールの途中の編集はレビューされず、差分が最後にまとめて溜まっていた。

### 変更

- `stop_hook_active` が true でも、skip するのは次の 2 つだけにした
  - `EXTERNAL_AI_POST_REVIEW_MODE` が `block` に解決されたとき (0.14.0 までと同じ一律の skip)
  - 直前の Stop で**この hook が**ターンを継続させたとき (指摘を `additionalContext` か `decision: "block"` で返したとき)
- 直前の Stop の継続の有無は state に 1 ビット (`continued_turn`) で持つ。毎回の Stop で読んで消すので、skip するのは継続させた次の Stop 1 回だけ。読めないときは skip 側に倒す
- `additionalContext` も `decision: "block"` と同じくターンを継続させる (公式 Hooks reference) ので、既定の context mode でも自分の指摘の直後は skip する
- block mode かの判定 (auto では `claude --version` の版数検出が走りうる) は、機能 off (`EXTERNAL_AI_POST_REVIEW=0`) と外部 AI CLI 未インストールの抜けより後に置いた。そうした利用者には、継続中の Stop で版数検出が走らない (0.14.0 と同じく即 return)

### Added

- plugin の icon (`assets/icon.png`) を足した。`claude plugin validate` の plugin directory checks が出す `ICON_MISSING` を解消する

## 0.14.0

**`post-implementation-review` の Stop が、40 KB を超える差分を同じ Stop の中で塊ごとに送るようにした。0.13.0 までは 40 KB の 1 塊だけを送り、残りを次の Stop (= 利用者が次に発言して応答が終わったとき) へ繰り越していた。送信回数が変わる挙動変更なので minor bump。**

### 症状

23 ファイル・diff 合計 約 172 KB の実装を終えた Stop で、レビューされたのは 6 ファイルだけだった。残りの 17 ファイルは「diff 合計 40 KB の予算に収まらないため次ターンに繰り越し」になり、完了報告には「指摘なし」と並んで出た。この差分を見終えるには、さらに 4 回の Stop が要る。中心のファイル (`creation.mjs` など) も繰り越し側に入っていた。

### 変更

- 差分を 40 KB ずつの塊に詰め (first-fit)、1 回の Stop の中で順に送る。待ち時間の上限は **Stop 全体で 1 つ** (0.13.0 までの 1 回の Stop の最悪値 600 + 15 秒と同じ) で、2 回目以降の送信は第一候補も含めて、Stop の起点からの経過 + その backend の timeout + 停止猶予が上限に収まるときだけ起動する。既定の timeout 300 秒・1 回 120 秒なら 3 回 (約 120 KB) 送れる。`EXTERNAL_AI_POST_REVIEW_TIMEOUT=600` にすると 1 回だけになる (= 0.13.0 と同じ)。`hooks.json` の Stop timeout と in-flight の TTL は変えていない
- 上限に収まらず送れなかった塊は、レビュー済みにせず次ターンへ繰り越す。通知では、次の応答の終わりに続きを送ることと、あと何回の応答終了で送り終える見込みかを出す (`… 待ち時間の上限 (10 分) に収まらないため次の応答の終わりに繰り越し (レビュー済みにはしません。あと約 1 回で送り終える見込み)`)
- 結果は塊ごとに確定する。返った塊は hash を記録し、返らなかった塊 (timeout / 失敗) だけを pending へ戻して通知する。1 つも返らなければ 0.13.0 と同じく全部を戻す
- 指摘のあった塊が複数あれば、送信ごとに見出し (`### 1/2`) を付けて 1 つの reason にまとめて返す
- Claude の文脈に返す指摘の合計は 32000 字まで (0.13.0 までの 1 回分 16000 字の 2 倍)。2 回目以降の送信は、ここまでの指摘と 1 回の出力の上限の合計が収まるときだけ行い、収まらない塊は送らずに繰り越す (`… この応答で返す指摘が多いため次の応答の終わりに繰り越し`)。指摘なしの塊はこの枠を使わない
- 完了通知は、複数回に分けて送ったときに `(…, 23 ファイル, 3 回に分けて送信: cursor=完了 / cursor=完了 / cursor=完了)` の形になる。1 回だけのときは 0.13.0 と同じ形
- `selection.run_review` に `started` (Stop 全体の起点) と `gate_first` (第一候補も予算で判定) を追加した

### 採らなかった案

- **並列送信**: Stop の待ち時間は短くなるが、cursor lock の下で子プロセスを常に 1 つにする前提と停止処理を崩し、外部サービスへの同時負荷も増えるため
- **種類 (ソース → テスト → docs) による並べ替え**: claim 順が崩れると「繰り越しが永久に続かない」保証の論拠が成り立たなくなる。塊を複数送れるようになったことで、並べ替えの動機 (中心のファイルが 1 塊に入らない) もほぼ消えた
- **今すぐ残りをレビューさせるコマンド**: 新しい入口が要るので、この版では作らない

commit 単位レビュー (PostToolUse(Bash)) は窓全体で 1 本のまま変えていない。

## 0.13.0

**`post-implementation-review` が cursor に渡すモデルを `composer-2.5` に変えた。cursor 側の既定 (`auto`) のままだと、差分レビューが 300 秒の timeout を毎回超えて一度も返らない作業ツリーがあった。挙動変更なので minor bump。**

### 症状

Stop の差分レビューと commit 単位レビューの両方が、毎回ちょうど「5分00秒 / cursor=失敗 → 結果を取得できず (timeout / 失敗)」で終わる。1 ファイル・約 3.7KB の小さな diff でも同じだった。失敗した差分は次ターンに持ち越されるので、次の Stop でもまた 5 分を使う。

### 原因 (実測)

同じ prompt と flags で、`--output-format stream-json` にして 9 ファイル・約 32KB の diff を流した (cursor-agent 2026.10.14):

| モデル | 所要 | ツール呼び出し | 結果 |
|---|---|---|---|
| `auto` (0.12.6 の既定) | 477s | 59 | REVIEW_CLEAN |
| `composer-2.5` (0.13.0 の既定) | 120s | 28 | 指摘 1 件 |
| `auto` + prompt で探索を 5 回までに制限 | 327s | 5 | REVIEW_CLEAN |

`auto` は result イベントの 0.6 秒後に正常終了しており、回答後に終わらないハングではない。時間の約 400 秒は思考で、ツール実行は約 11 秒。探索回数を絞っても 300 秒を切らないので、prompt ではなくモデルを変えた。

> **更新後にレビューが毎回数秒で「失敗」になる場合**、使っている Cursor の契約で `composer-2.5` が使えない可能性がある (この経路では cursor の stderr を表示しない)。`EXTERNAL_AI_POST_REVIEW_CURSOR_MODEL=auto` で 0.12.6 までと同じモデルに戻るか、`cursor-agent --list-models` に出る別の名前を指定する。

### 変更

- `EXTERNAL_AI_POST_REVIEW_CURSOR_MODEL` を追加 (既定 `composer-2.5`)。`auto` で 0.12.6 までと同じ動きに戻る。値は検証せずに渡し、使えない名前なら cursor が約 3 秒で失敗して「失敗」と通知される。`-` で始まる値と空白を含む値は既定に倒す
- `_common/cursorcli.readonly_argv` と `_common/backends/cursor.run` が任意の `model` を受け取る。`--model=<値>` の 1 トークンで `READONLY_FLAGS` の後ろ・プロンプトの前に入る。`model` を渡さない `explore-parallel` / `exitplan-review` の起動 argv は変わらない

## 0.12.6

**テスト整理 (挙動の変更なし)。テストが起動する git の隔離を固め、`exitplan-review` の fake CLI の stdin テストが負荷で落ちる見込みを消した (patch bump)。** 製品コード・`hooks.json`・README は変えていない。

### 1. 外側の env の `GIT_DIR` などが、テストが起動する git にそのまま漏れていた

`post-implementation-review` の tests で `GIT_DIR=<別 repo>` を置いて流すと、テストは OK のまま、その別 repo に commit が 1 件作られ、config に `user.name=test` が書かれた (修正前の版で再現。`exitplan-review` の `init_repo` も同じ形)。`git -c` の配下や git の hook の中から suite を流すと起きる。helper と基底クラスは `HERMETIC_GIT_ENV` を足すだけで、外側の repo の場所を変える env は外していなかった。

- 外すもの (`OUTER_GIT_LEAKS`): `GIT_DIR` / `GIT_WORK_TREE` / `GIT_INDEX_FILE` / `GIT_COMMON_DIR` / `GIT_OBJECT_DIRECTORY` / `GIT_ALTERNATE_OBJECT_DIRECTORIES` / `GIT_NAMESPACE`、`GIT_CONFIG_PARAMETERS` (`GIT_CONFIG_COUNT` に勝つ)、旧来の接尾辞なしの `GIT_CONFIG` (あると `git config --get` がその file だけを読む)、`git rev-parse --local-env-vars` が挙げる残り (`GIT_IMPLICIT_WORK_TREE` / `GIT_GRAFT_FILE` / `GIT_NO_REPLACE_OBJECTS` / `GIT_REPLACE_REF_BASE` / `GIT_PREFIX` / `GIT_SHALLOW_FILE`)、`GIT_TEMPLATE_DIR` (`git init` が外側の template の hook を写し、テストの commit のたびに外側の hook が走る。外側に置いて流すと、suite は green のまま外側の hook が数百回走った)。`GIT_CONFIG_COUNT` 系は外さない (`HERMETIC_GIT_ENV` が同じ名前で上書きするので、混ぜる向きを床が見られる)
- 外す場所: git を起動する helper (`git` / `init_repo`。新しい `hermetic_env()` を通す)、テスト本体が直接起動する git (`test_commit_flow` の revert / merge)、env を当てる基底クラス (`post-implementation-review` の `HookTestCase` / `GitScanTestCase` / `ReviewSetTestCase`、`exitplan-review` の `HookTestCase`)。基底クラスでも外すのは、hook の関数が env を渡さず `os.environ` を継承して git を起動するため
- 床 (`test_hermetic_env`) の「patch していない」状態を作る `isolate_git_config` も、`GIT_CONFIG_*` の前方一致で外れない `GIT_CONFIG` と、repo の場所を変える env を外す
- 外側に 16 個すべてを置き、別 repo (config / refs / reflog / index) が変わらないこと、外側の template の hook が写されず走らないこと、渡した path に自分の repo ができることを固定した。helper / 基底クラスごとに、置いた env が `os.environ` から消えていることも見る

### 2. repo を作る helper の git の起動を 1 か所だけ迂回させても、どの床も気付かなかった

maintenance を見る床は `commit` が起動する maintenance しか見ず、起動した git の env を捕まえる前提も「どれか 1 つが持つ」(`any`) だった。`config user.name` や `add`、`init_bare_origin` の設定書き込みだけが helper を迂回しても (env を渡さない `subprocess.run`)、全部 green のままだった。迂回した git は `HERMETIC_GIT_ENV` を持たないので、開発者の global の config (`core.hooksPath` / `init.templateDir` など) を読み、外側の `GIT_DIR` に向かう (外側の env の `GIT_TEMPLATE_DIR` などは、迂回しない git にも漏れていた。上の 1 で外す)。

- `post-implementation-review`: helper が起動する git を `subprocess.Popen` の層ですべて記録し (`run` / `check_*` を同じ場所で捕まえる)、**すべて**が `HERMETIC_GIT_ENV` を持ち `OUTER_GIT_LEAKS` を持たないことを `all` で見る。前提として起動の件数の下限 (雛形の初期化 5 回 / `init_bare_origin` 6 回) を先に確かめる。`exitplan-review` の `init_repo` も同じ形 (下限 1 回)
- 起動を記録する道具 (`record_git_launches`) が記録に値を足すと (`{**env, **HERMETIC_GIT_ENV}` など)、迂回した git もこの床を通る。`HERMETIC_GIT_ENV` を持たない既知の env と、env を省略した起動で `git --version` を走らせ、記録が渡された env (省略時は継いだ `os.environ`) と完全一致することを見る自己確認を、両 suite に足した
- 同じ型の穴が、自動 maintenance を見る床の wrapper の spy (`subprocess.run` を包む) にもあった。床の自己確認 (`TestTheSystemMarkerIsLive` / `TestTheIsolatedEnvStopsNothing`) は spy を通らずに `os.environ` を写していたので、spy が止める側の値を記録に足し、当てる側が同じ値を渡し損ねると、どちらも気付かなかった。自己確認は、床の env をそのまま渡す git を spy に通し、spy が捕まえた env で見る形にした (両 suite)
- tests 直下の git を起動しうる呼び出し (`run` / `Popen` / `check_call` / `check_output` と、受け手が `subprocess` の `call`。`mock.call(...)` は数えない) のうち、第 1 引数が git 以外の list / tuple のリテラルであるものを除くすべてが `env=hermetic_env(...)` を渡していることを、AST で全 file から確かめる構造テストを足した (実行して見る床では、テスト本体が直接起動する git は見えない)。argv を tuple・変数・`*` 展開・式で組んだ起動も対象にする (`sh -c` のように別のプログラム越しに起動する git は見えない)。拾う形は見本の source で形ごとに確かめ、実際の tests への前提は件数ではなく「helper の起動を拾えていること」で見る
- `HERMETIC_GIT_ENV` を `setUp` で patch する基底クラスの集合と、`_ProductGitChecks` の具体クラスが組む基底クラスの集合を AST で突き合わせる構造テストを足した (これまでは `CLAUDE.md` の文書の規律だけだった)

### 3. `exitplan-review` の fake CLI の stdin テストが、負荷で偽 CLI の 1 秒の timeout を超えて落ちる見込み

`test_cli_timeout` の `FakeCliTestCase` は、全クラスでレビュアーの timeout を 1 秒に patch していた。timeout の経路を見ない `TestReviewerArgvAndStdin` (argv / stdin / 出力 / 失敗系) も同じ値で、負荷で偽 CLI の bash の起動が 1 秒を超えると `None != 'REVIEW_CLEAN'` で落ちる (並列負荷下で 1 回観測)。timeout を見ないクラスは 60 秒を使う形に分けた (偽 CLI は即座に終わるので待たない)。timeout の経路を見る `TestReviewerTimeout` は今の値のまま。`test_output_is_truncated_to_max_chars` は、レビュアーが `None` を返したとき `len(None)` の error ではなく assertion で落ちるようにした。クラスごとの timeout の値 (timeout を見ないクラスは長い値、見るクラスは短い値) を直接見るテストを 1 件ずつ足した (無負荷では、長い値を短い値に戻しても他のテストは通るため)。

### 確認

- 修正前の版の複製に外側の `GIT_DIR` / `GIT_WORK_TREE` を置いて両 suite を流すと、別 repo の config に `user.name=test` が書かれ、`post-implementation-review` は 358 件が error、`exitplan-review` は 2 件が failure。修正後は両 suite が green (476 件 / 99 件) で、別 repo の config / refs / reflog は流す前後で一致した
- 外側に 16 個すべて (repo の場所は別 repo、`GIT_TEMPLATE_DIR` は目印を書く hook を持つ template) を置き、空の env から両 suite を流した: 外側の 9 個だけを外す版では両 suite が green のまま外側の hook が 2286 回走り、今回の版では 0 回で、別 repo は前後で一致した
- 起動を記録する道具が記録に値を足し、かつ helper (`post-implementation-review` は `config user.name`、`exitplan-review` は `git init`) が迂回する変異は、記録器の自己確認の assertion で落ちる (足す前は生き残った。迂回だけの変異は元の床が落とす)。床の wrapper の spy が止める側の値を記録に足し、当てる側が同じ値を渡し損ねる変異 (`post-implementation-review` 2 件、`exitplan-review` 3 件) は、床の自己確認の assertion で落ちる
- 構造テストは、既存の起動を残したまま tuple の argv / 変数の argv / `subprocess.call` で env を渡さない git を足す変異と、走査が list だけを見る・`call` の受け手を見ない・`args=` を見ない変異で落ちる。外側の漏れの一覧から新しい 7 個を 1 個ずつ外す変異は、両 suite で落ちる。timeout の値を見るテストは、全クラスを短い値 / 長い値に揃える変異で落ちる
- 以上の変異は、空の HOME・自動 maintenance を止める設定を持つ HOME・除外ファイルを持つ HOME の 3 通りで、すべて assertion の失敗のみで検出された (Python 3.11)
- 0.12.5 の床が殺していた変異 (helper が env を渡さない / 混ぜる向きが逆 / commit が helper を迂回 / `GIT_CONFIG_COUNT` 系を渡さない / `GIT_CONFIG_NOSYSTEM` を渡さない) は、修正前の版で全て検出されることを確かめた上で、今回の版でも全て assertion の失敗で検出される (`post-implementation-review` 5 件、`exitplan-review` 4 件)
- 今回の穴の変異: 修正前の版では `config user.name` だけを迂回しても生き残る。今回の版では、迂回する 1 か所 (`init` / `config` ×2 / `add` / `add` を `check_call` で / `init_bare_origin` の `init --bare` / 設定書き込み) を 1 件ずつ変えた 7 変異が全て新しい床の assertion で落ちる。`commit` の迂回は元の床が拾う
- 外側の漏れを外さない変異 (`hermetic_env` が外さない、`OUTER_GIT_LEAKS` から 1 項目ずつ外す 9 件、`scrub_outer_git_env` が何もしない、各基底クラスが外さない、`isolate_git_config` が前方一致だけ、直接起動が `hermetic_env` を使わない 2 件、基底クラスの具体クラスを欠く) は、`post-implementation-review` の 30 件中 29 件が assertion の失敗のみで検出され、残り 1 件 (`OUTER_GIT_LEAKS` から `GIT_CONFIG` を外す) は assertion の失敗に加えて、漏れた `GIT_CONFIG` で git が書けず error になる既存テストが混在した。`exitplan-review` は 17 件すべて assertion の失敗のみ
- timeout の経路を見ない 3 件の修正: `TIMEOUT` を 0.01 秒にしても `TestReviewerArgvAndStdin` は落ちない (修正前の版では 3 件が落ちる)。timeout を見ないクラスの値を極小にすると落ちる。timeout の経路を見る `TestReviewerTimeout` は、timeout 時に process group を止めない変異と、timeout で `None` を返さない変異で落ちる
- マージ前レビューの追加指摘 (テストだけ): 記録器の自己確認の既知の env に `OUTER_LEAKS` も入れ (記録から外側の漏れを落とす変異と、`hermetic_env` が `GIT_PREFIX` を外さない変異の組が、両 suite で生き残っていた)、プローブの `git --version` を helper の起動と同じ形 (`cwd` あり・`check=True`・`capture_output=True`) にした (`cwd` 付きの起動にだけ値を足す spy と `GIT_CONFIG_NOSYSTEM` を落とす `hermetic_env` の組が生き残っていた)。argv などに条件づけた退行は固定の argv のプローブでは原理的に残ることを、記録器と床の spy の docstring に書いた。`post-implementation-review` の AST 走査は、見本に class / 関数 / with の中の起動と `**` 展開だけの起動 (`subprocess.run(**opts)`) を足し、走査が後者を素通しする穴を塞ぎ、実ツリーの前提を `_testutil.py` と `test_commit_flow.py` の両方を拾えていることに戻した (class の配下を走査しない変異が生き残っていた)。上の 4 変異と `**` を素通しに戻す変異は、assertion の失敗で落ちる

## 0.12.5

**テスト整理 (挙動の変更なし)。`_common` と `explore-parallel` の suite の待ちを縮め、並列負荷で probe が timeout する flaky を構造的に消した (patch bump)。** 製品コード・`hooks.json`・README は変えていない。

- 待ちの短縮: 猶予・確認の待ちをテストが検証する境界の直上まで縮め、偽 CLI は温めた launcher への symlink にして、新しく書いたスクリプトの初回 exec の遅さ (macOS) をテストの待ちから外した。後者が、負荷下で probe の 1.5 秒の timeout を超える flaky の原因だった
- 削除 (`explore-parallel` 7 件・`_common` 1 件): 消すテストが殺していた変異を、削除後の残りのテストが全て殺すことを確かめた上で、同じ義務を見る別テストと重なるものだけを消した。一部は assert を受け皿のテストへ移してから消した
- 強化: どのテストも殺していなかった変異 (空ガード) を殺すようにした。`explore-parallel` の 3 件と、`_common` の 2 件 (`stdin` が `/dev/null` であること、応答しない probe が timeout 内に返ること)。前提が失効した docstring も直した
- 統合: `test_settings` の 2 族と `test_sentinel` の 1 族を表駆動 + subTest にまとめた (ケース数は不変。元のテスト名はケースのラベルとして残した)
- suite: `_common` 170 → 162 件 / 約 33 → 10 秒、`explore-parallel` 88 → 81 件 / 約 38 → 13 秒 (macOS、無負荷。ここだけの計測で CI は未計測)
- `post-implementation-review` の suite: 各テストの setUp で git を 5 回起動していた初期コミット済み repo の作成 (`init_repo`) を、プロセスで 1 回だけ本物の初期化をして、各テストにはそのコピーを渡す形にした。テスト本体は変えていない。自動 maintenance 対策の床 (`test_hermetic_env`) は、雛形を空にして本物の初期化をその場で走らせる形に直した (コピーでは git が起動されず、床が空になるため)。`init_repo` は雛形の作成を env の patch で包まない (helper の `git()` が毎回 `HERMETIC_GIT_ENV` を足すので冗長で、包むと床が「patch していない」状態で作った env を上書きし、helper の当て損ねが見えなくなる)。床には前提を足した: helper が git に渡す前の `os.environ` は止める側の値を持たない。件数は 462 件のまま、約 93 → 約 59 秒 (macOS、負荷はやや高め)。重複テストの削除・統合は、変異による確認が要るため今回は見送った

### 確認

- 削除・強化・縮めた待ちの境界を突く変異 38 件 (`explore-parallel` 29、`_common` 9) を、使い捨てのコピーで 1 件ずつ流し、36 件は assertion の失敗のみで検出され、残り 2 件 (`explore-parallel` の起動可否の既定値と guard の反転) は assertion の失敗と error (変異で起動できなくなったテスト) が混在した。この 2 件は修正前の版でも同じ分類だった
- 雛形化した `init_repo` の床: `git()` が env を足さない / 混ぜる向きが逆 / commit が helper を迂回 / `GIT_CONFIG_COUNT` 系を渡さない / `GIT_CONFIG_NOSYSTEM` を渡さない、の 5 変異が `test_hermetic_env` の assertion の失敗で検出された
- 負荷下の反復: 2 つの `explore-parallel` suite と `_common` suite を同時に 6 回ずつ流して全て green (修正前は並列負荷で失敗が出ていた)

## 0.12.4

**テスト整理 (挙動の変更なし)。自動 maintenance 対策の床 (0.12.3 で足した `tests/test_hermetic_env.py`) の穴 4 件を直した (patch bump)。** hook・`hooks.json`・README の挙動は変わらない。穴はどれも、修正前に変異か実測で実在を確かめた (最後の「確認」の節)。

### 1. 床の側の隔離が、global / system の config の渡し損ねを埋めていた

0.12.3 の床は、「patch していない」状態を作るときに `GIT_CONFIG_NOSYSTEM=1` を床の側で立てていた
(post-implementation-review は `empty_global_config`、exitplan-review は `_envs_passed_by_init_repo` の中)。
そのため、定数・helper・基底クラスが `GIT_CONFIG_NOSYSTEM` / `GIT_CONFIG_GLOBAL` を渡し損ねても、床の env が
埋めて通った。自動 maintenance を止めることは固定できていたが、コメントと 0.12.3 の項が宣言している
「global / system の config を読ませない」は固定できていなかった。hook が起動する git の床も、
`GIT_CONFIG_COUNT` だけで満たせる 4 設定の `--get` しか見ておらず、しかもその `--get` は global の
fixture でも満たせたので、`GIT_CONFIG_COUNT` が届いているかも見えていなかった。この床が見る基底クラスも
`HookTestCase` だけだった。

- 床の側では `GIT_CONFIG_NOSYSTEM` を立てない。`HOME` / `XDG_CONFIG_HOME` を空の dir に向け、system の
  config は `GIT_CONFIG_SYSTEM` で目印の file (`hermetic.system = read` だけを持つ) に向ける。
  `GIT_CONFIG_NOSYSTEM` が効いていれば目印は読まれないので、効いているかを値で見られる
  (`git config --get hermetic.system` が未設定 = 終了コード 1)
- 床を足した。どれも `GIT_CONFIG_NOSYSTEM` / `GIT_CONFIG_GLOBAL` / `GIT_CONFIG_COUNT` が届いているかを見る
  - post-implementation-review の hook が起動する git の床 (`_ProductGitChecks`): global として fixture を
    読むこと (`git config --global --list` が 5 設定と完全一致。基底クラスが `GIT_CONFIG_GLOBAL` を張って
    いる) と、system の目印を読まないこと (基底クラスが `GIT_CONFIG_NOSYSTEM` を張っている) を、別のテスト
    として足した。4 設定の `--get` は、repo 自身の config に逆の値 (`maintenance.auto=true` /
    `gc.auto=6700` など。`OPPOSITE`) を書いてから見る。env (`GIT_CONFIG_COUNT`) は repo 自身の config に
    勝ち、fixture は負けるので、止める側の値は `GIT_CONFIG_COUNT` が届いているときだけ見える
  - この床は、`HERMETIC_GIT_ENV` を自前で張る基底クラス 3 つ (`HookTestCase` / `GitScanTestCase` /
    `ReviewSetTestCase`) のそれぞれで見る (検査を mixin にし、基底クラスごとに具体クラスを置いた)。hook の
    関数を直接呼ぶ後ろの 2 つを見ていなかったので、そちらが env を張らなくなっても、空の HOME では何も
    落ちなかった (開発者の global の ignore がある HOME で、初めて `test_gitscan` / `test_review_set` が落ちる)
  - 定数の床 (`TestEachSourceOfTheSettingsOnItsOwn`) にも、system を読ませないことを足した。helper の床
    (`TestHelpersStopBackgroundMaintenance`) は、床が `GIT_CONFIG_NOSYSTEM` を立てなくなったので、既存の
    前提 (`HERMETIC_GIT_ENV` の全項目が helper の git に届いている) が `GIT_CONFIG_NOSYSTEM` の抜けも拾う
  - exitplan-review: `init_repo` が渡した env が system の目印を読まないこと。隔離した HOME と目印は、
    その env を使い終わるまで残す。目印が問い合わせの時点で読めることも、同じ env から
    `GIT_CONFIG_NOSYSTEM` だけを外して前提として見る (消えていると、「読めないから未設定」で通ってしまう)
  - 両 suite: 目印が、`GIT_CONFIG_NOSYSTEM` を立てなければ読め、立てれば読まれないこと
    (`TestTheSystemMarkerIsLive`)。「目印が読まれない」という確認は、目印がそもそも読めない状態でも
    成り立つので、道具の側を先に確かめる
  - 外側の env (開発者の shell など) の `GIT_CONFIG_*` が、渡し損ねを埋めないよう、床の先頭で外す
    (`isolate_git_config`、hook が起動する git の床の `setUp`、定数の `GIT_CONFIG_COUNT` だけを見る床)
- 床の env だけでは、どの経路も止める側にならないことを見るテストを足した (hook が起動する git の床の
  `test_the_floor_alone_stops_nothing`)。基底クラスに当てさせる前の env に戻して `_hook_git` で git を
  起動し、repo に書いた逆の値がそのまま見え、global は空で、system の目印は読めることを見る。床が止める側の
  値 (`GIT_CONFIG_NOSYSTEM`、fixture を指す `GIT_CONFIG_GLOBAL`、止める側の `GIT_CONFIG_COUNT`) を持つ形に
  戻ると、基底クラスの当て損ねを床が埋めて、他の床が黙って通る。`_hook_git` の中身を写さずに呼ぶので、
  問い合わせのたびの隔離に止める側の値が足される退行も、このテストが見る
- 同じ自己確認を `isolate_git_config` の床にも、両 suite で足した (`TestTheIsolatedEnvStopsNothing`)。
  post-implementation-review の helper・定数・検出器・plain bare の床と、exitplan-review のすべての床は、
  この関数で「patch していない」状態を作る。その env だけで起動した git で、global は空で、4 設定は外側に
  置いた値そのもの (`maintenance.auto=true` だけが見え、残りは未設定) であることを、完全一致で見る。床が
  止める側の値 (fixture を指す `GIT_CONFIG_GLOBAL`、止める側の `GIT_CONFIG_COUNT`) を持つ形に戻ると、
  helper・定数・`init_repo` の当て損ねを床が埋めて黙って通る (`GIT_CONFIG_NOSYSTEM` は
  `TestTheSystemMarkerIsLive` が見る)。この 2 つの自己確認は `isolate_git_config` を直接呼ばず、それを呼ぶ
  床 (exitplan-review は `init_repo` の床、post-implementation-review は helper の床) を通し、当てる側を
  呼ぶ直前の env で見る (exitplan-review の 0.12.3 は `GIT_CONFIG_NOSYSTEM` をその床の中で立てていた)。
  当てる側は呼ばないので、当てる側の前提 (post-implementation-review では、helper の git に定数の全項目が
  届いていること) は通らない。
  exitplan-review の床の問い合わせも、`TestTheIsolatedEnvStopsNothing` と同じ `query_git` で行う (問い合わせの
  道具が床と自己確認で別だと、床の道具だけに足された値を、自己確認が見ない。`query_git` に足された
  `GIT_CONFIG_NOSYSTEM` は、`TestTheSystemMarkerIsLive` ではなく system の床の前提が落とす)

### 2. helper が env を混ぜる向きの逆転を、床が見ていなかった

helper は `{**os.environ, **HERMETIC_GIT_ENV}` で env を作る (定数の値が勝つ)。向きを逆にして外側の env を
勝たせる変異は、床の側が外側の `GIT_CONFIG_*` を全部外していたので、外側の値が無く、結果が変わらなかった
(両 suite で生き残った)。`isolate_git_config` は外側を外した後に、止めない側の値 (global は空、
`GIT_CONFIG_COUNT=1` で `maintenance.auto=true`。`OUTER_NON_STOPPING_ENV`) を置くようにした。helper や定数の
値が勝っていれば止まり、向きを逆にすると止まらない (post-implementation-review では、push 先の bare repo の
挙動の床まで落ちる)。hook が起動する git の床も同じ: `setUp` で外側の `GIT_CONFIG_*` を外した後に同じ値を
置いてから基底クラスに当てさせるので、基底クラス (3 つのそれぞれ) が env を混ぜる向きを逆にする変異も落ちる。

### 3. 挙動の床に、陽性対照が無かった (post-implementation-review)

床は「maintenance / gc の起動が 0 件」を見るので、検出器 (`trace_events` / `spawned_maintenance`) が何も
拾えない状態でも通る (前提で見ているのは `command_names` が `commit` を拾えることだけ)。検出器の event 名・
argv の位置・サブコマンド名の綴りを壊す変異が、3 件とも生き残った。止める設定を渡さない commit で、検出器が
起動を 1 件以上拾うことを確かめるテストを足した (`TestTheDetectorSeesMaintenance`)。
`maintenance.autoDetach=false` / `gc.autoDetach=false` だけは渡し、起動した maintenance を前景で終わらせる
(背景へ切り離すと tempdir の後始末と競合して、この対照自身が `Directory not empty` で落ちうる)。

### 4. git の既定の除外ファイルが外れていなかった (post-implementation-review)

`GIT_CONFIG_GLOBAL` を指しても、git の既定の除外ファイル (`$XDG_CONFIG_HOME/git/ignore`。`XDG_CONFIG_HOME` が
未設定か空なら `~/.config/git/ignore`) と属性ファイルは外れない (config ではなく環境変数と HOME で決まる)。
hook は `git status` と `git ls-files --others --exclude-standard` の出力で未追跡を判定するので、開発者の
global の ignore が結果を変えうる。実測: `~/.config/git/ignore` に `.env` があるだけで、無変異のコードで
suite のテスト 2 件が error になった (`git add -A` が `.env` を拾わず、続く `git commit` が失敗する。
`test_gitscan` と `test_stop_flow` に 1 件ずつ)。

- `HERMETIC_GIT_ENV` に `XDG_CONFIG_HOME` (テストプロセスごとの空の dir。`HERMETIC_XDG_CONFIG_HOME`) を
  足した。基底クラス 3 つ (`HookTestCase` / `GitScanTestCase` / `ReviewSetTestCase`) と helper は定数を
  そのまま使うので、まとめて効く。空でない `XDG_CONFIG_HOME` があれば git は `~/.config/git/ignore` を
  読まない (実測) ので、`HOME` は差し替えない
- 床を足した。外側の env の `XDG_CONFIG_HOME` が指す先に ignore を置き、その ignore が、置いた先を向いた
  env では効くこと (前提: 空の床にしない) を確かめたうえで、効かないことを 2 か所で見る。定数を重ねた
  env (定数の床) と、基底クラスが張った env のままの hook の判定 (`gitscan.untracked_among`。hook が
  起動する git の床。基底クラス 3 つ)。どちらも、除外されるはずの名前が未追跡として見えれば、除外ファイルを
  切り離せている。hook が起動する git の床の前提は、置いた先を明示した env ではなく、床の env の
  `XDG_CONFIG_HOME` (setUp が ignore を置いた先) のままで効くことを見る。基底クラスが `XDG_CONFIG_HOME` を
  当て損ねたときに hook の git が見るのは床の XDG なので、置いた先を明示すると、床が XDG を置いた先に
  向け損ねる退行が、その当て損ねを隠す
- ignore は、`XDG_CONFIG_HOME` が指す先と、`XDG_CONFIG_HOME` が空のときに git が読む
  `$HOME/.config/git/ignore` の両方に置き (hook が起動する git の床は `HOME` もそこに向ける)、HOME の側が
  効くことも前提として見る。XDG の側にだけ置くと、定数の `XDG_CONFIG_HOME` が空になる変異 (git は HOME の
  側に戻る) を見落とす
- exitplan-review の定数には足さない: この suite には git の status / 未追跡 / diff の出力を読むテストが
  無い (`init_repo` は `git init` だけ、hook が起動する git は `rev-parse --show-toplevel` だけ)

### 文言

「ローカルの実行だけでは気付けない」(下の 0.12.3 の項、`post-implementation-review/tests/_testutil.py`、
`post-implementation-review/CLAUDE.md`) は、git が gc 戦略の版 (2.50 系) であることを前提にした
文だったので、「gc 戦略が既定の版 (2.50 など) で流すだけでは気付けない」に直した。

`post-implementation-review/tests/_testutil.py` の設定の説明は、「`maintenance.auto=false` / `gc.auto=0`:
そもそも自動 maintenance を起動しない」と 1 行にまとめていたが、git 2.50 の実測と合わなかった。
`gc.auto=0` だけでは、`git commit` が起動する `git maintenance run --auto` の起動は止まらない (止めるのは
`maintenance.auto=false`)。`gc.auto=0` が止めるのは、起動された maintenance の gc の実行 (自動条件を強制した
repo で確かめた)。2 行に分けた。あわせて、global の設定を読ませない理由の例示を、その plugin の hook が
実際に読む出力を変える設定に直した。post-implementation-review は変更ファイル名の一覧・patch・未追跡の
一覧を変えるもの (`diff.renames=false` / `diff.external` / `diff.noprefix` / `core.excludesFile`。
`color.ui=always` は hook が `--no-color` を付けるので出力を変えない)。exitplan-review は、今は開発者の設定で
結果が変わる経路が無い (この suite の git は `init_repo` の `git init` と、hook の `rev-parse --show-toplevel`
だけ。敵対的な global / system の設定でも 90 件が OK) ことをそのまま書き、commit するテストを足すと効く設定
(`core.hooksPath` / `init.templateDir`。開発者の hook が走る) を、先に揃えておく理由にした。

`post-implementation-review/tests/test_hermetic_env.py` (`empty_global_config` の docstring) と
`post-implementation-review/CLAUDE.md` にあった「`maintenance.auto=false` (2.55 では `gc.auto=0` でも同じ)」は、
git 2.55 で確かめていない主張だったので、括弧ごと外して「自動 maintenance を止める設定
(`maintenance.auto=false` など)」にした (git 2.50 では、上のとおり `gc.auto=0` だけでは起動が止まらない)。

### 確認

suite 全体は 1 回ずつ、mutation は `test_hermetic_env.py` だけを逐次 (HOME は、空 / `~/.gitconfig` に 5 設定
すべてがある / `~/.config/git/ignore` に `.env` などがある、の 3 通りで流し、落ちる集合は同じ)。床の
自己確認を床に通した後の取り直しでは、post-implementation-review の既存の変異の一部を空の HOME だけで流し、
落ちる集合が通す前と同じことを確かめた。

- 部分適用の変異 (定数 / helper / 基底クラスのそれぞれで `GIT_CONFIG_NOSYSTEM` を外す・`GIT_CONFIG_GLOBAL` を
  外す・`GIT_CONFIG_COUNT` だけにする。exitplan-review は基底クラスが git の env を張らないので、定数と
  helper だけ) は、修正前に 15 件のうち 7 件が生き残った (post-implementation-review: 定数が
  `GIT_CONFIG_NOSYSTEM` を持たない / helper がそれを外す / 基底クラスが `GIT_CONFIG_NOSYSTEM` を外す・
  `GIT_CONFIG_GLOBAL` を外す・`GIT_CONFIG_COUNT` だけ張る。exitplan-review: 定数が `GIT_CONFIG_NOSYSTEM` を
  持たない / helper がそれを外す。このとき測った基底クラスは `HookTestCase` だけ)。修正後は、基底クラスの
  3 件を基底クラス 3 つ (`HookTestCase` / `GitScanTestCase` / `ReviewSetTestCase`) のそれぞれに当てた 21 件
  すべてが、`errors=` ではなく assertion の失敗 (`failures=`) で落ちる
- 床が見る基底クラスを 3 つにした: `GitScanTestCase` / `ReviewSetTestCase` が env を張らない・
  `XDG_CONFIG_HOME` を外す変異 4 件は、床が `HookTestCase` だけを見ていた間は生き残り、3 つにした後は
  assertion で落ちる
- repo 自身の config に逆の値を置いて `GIT_CONFIG_COUNT` を見る: `HookTestCase` が `GIT_CONFIG_COUNT` だけを
  張らない変異は、逆の値を置く前は 3 つの HOME のすべてで生き残り (fixture が `--get` を満たす)、置いた後は
  assertion で落ちる。`HookTestCase` が `GIT_CONFIG_NOSYSTEM` を外す・`GIT_CONFIG_GLOBAL` を外す・
  `GIT_CONFIG_COUNT` だけ張る・`XDG_CONFIG_HOME` を外す変異と、定数から `XDG_CONFIG_HOME` を消す変異は、
  逆の値を置く前と同じテストが落とす (定数の変異は、床が見る基底クラスを増やした分だけ落ちる件数が増える)
- 穴 2・3 の変異 (helper の env を混ぜる向きの逆転は両 suite、検出器を壊す変異は post-implementation-review)
  は、修正前にすべて生き残った (逆転 2 件と、検出器の event 名・argv の位置・サブコマンド名の綴りの 3 件)。
  修正後は、trace が常に空になる検出器の変異を足した 1 件も含めて、すべて assertion で落ちる。基底クラスが
  env を混ぜる向きを逆にする変異は、hook が起動する git の床が外側の値を外すだけだった間は生き残り
  (`HookTestCase` で測った)、止めない側の値を置いた後は、基底クラス 3 つのそれぞれで落ちる
- 穴 4 は、修正前の定数に `XDG_CONFIG_HOME` が無いので、上の実測 (無変異のコードの suite が error になる) で
  示した。修正後は、定数・helper・基底クラス 3 つから `XDG_CONFIG_HOME` を外す変異と、切り離し先の dir に
  ignore を置く変異が、assertion で落ちる。除外ファイルは XDG と HOME の両方の場所に置いて見る: 定数の
  `XDG_CONFIG_HOME` が空になる変異は、XDG の側にだけ置いていた間は 3 つの HOME のすべてで生き残り、HOME の
  側にも置いた後は、定数の床と hook が起動する git の床 (基底クラス 3 つ) が落とす。定数の `XDG_CONFIG_HOME`
  が開発者の `~/.config` を指す変異は、構造上殺せないので見送った (開発者の本物の HOME に ignore を置かずに
  落とすには、dir が空であることを構造で確かめるしかなく、変異としても不自然)
- 足した床自身も変異で確かめた。目印の用意を壊す 4 件 (床の側が `GIT_CONFIG_NOSYSTEM` を立てる /
  `GIT_CONFIG_SYSTEM` を目印に向けない / 目印のキー名が違う / 目印の file が空) は、post-implementation-review
  では `TestTheSystemMarkerIsLive` と床の自己確認 (`test_the_floor_alone_stops_nothing`) が落とす (自己確認を
  足す前は、前者だけが落としていた)。exitplan-review では、床の側が `GIT_CONFIG_NOSYSTEM` を立てる変異は
  `TestTheSystemMarkerIsLive` だけが落とし、残りの 3 件は `TestTheSystemMarkerIsLive` と system の床の前提が
  落とす (`TestTheIsolatedEnvStopsNothing` は目印を見ないので、足しても変わらない)。止めない側の外側 env を
  置かない版は、両 suite で `TestTheIsolatedEnvStopsNothing` が落とす (global を空の file に向ける
  `GIT_CONFIG_GLOBAL` も無くなるので、`git config --global --list` が読めずに終了コード 128 で落ちる。外側の
  `GIT_CONFIG_COUNT` だけを置かない版は、`maintenance.auto=true` が見えないことで落ちる)。
  外側 env をまったく置かない版に env を混ぜる向きの逆転を重ねても、exitplan-review では落ちるテストが
  増えない (その env が逆転を
  見えるようにしている証拠。このテストを足す前は、この組が生き残っていた)。post-implementation-review は、
  定数の `XDG_CONFIG_HOME` を床の値が上書きするので、置かなくても逆転を helper の床が落とす
- 床の自己確認は、hook が起動する git の床の `setUp` が `GIT_CONFIG_NOSYSTEM` を立てる変異、床の外側の
  `GIT_CONFIG_GLOBAL` が fixture を指す変異、床の外側の `GIT_CONFIG_COUNT` が止める側の値を持つ変異 (後ろの
  2 つは、基底クラスの同じ値の抜けと組にして、床が当て損ねを埋める形にした) を、このテストだけが
  assertion で落とす
- 床の自己確認は `_hook_git` を通す: 問い合わせのたびの隔離 (`_hook_git` の中) が `GIT_CONFIG_NOSYSTEM` を
  立て、`HookTestCase` が `GIT_CONFIG_NOSYSTEM` を外す組は、自己確認が `_hook_git` の中身を写していた間は
  生き残り (他の床は `_hook_git` を通るので、隔離の値が基底クラスの抜けを埋める)、`_hook_git` を通した後は、
  自己確認が具体クラス 3 つのそれぞれで assertion で落とす。上の床の側の変異と、目印の用意を壊す変異の
  落ち方 (件数) は変わらない
- `isolate_git_config` の自己確認 (`TestTheIsolatedEnvStopsNothing`): 床 (`isolate_git_config`) が止める側の
  値を持ち、helper・定数・`init_repo` が同じ値を外す組のうち、次のものは、このテストを足す前は生き残り、
  足した後はこのテストだけが assertion で落とす。post-implementation-review では、床が止める側の
  `GIT_CONFIG_COUNT` を持ち、helper がそれを渡さない組 (検出器の床は `GIT_CONFIG_COUNT` を自前の値で上書き
  するので、そこでも気付けない)。exitplan-review では、床の `GIT_CONFIG_GLOBAL` が fixture を指す組と、床が
  止める側の `GIT_CONFIG_COUNT` を持つ組 (どちらも、定数から消す形と `init_repo` が渡さない形の両方)。
  post-implementation-review の残りの組 (`GIT_CONFIG_GLOBAL` の 2 組と、定数から `GIT_CONFIG_COUNT` を消す組) は、
  足す前から他の床が落としていた (足した後は、このテストも落とす)。定数や helper だけを壊す変異の落ち方は
  変わらない
- 床の自己確認を、`isolate_git_config` を呼ぶ床 (exitplan-review は `init_repo` の床、post-implementation-review
  は helper の床) を通す形にした。その床が `isolate_git_config` の後に止める側の値を足す変異は、自己確認が
  `isolate_git_config` を直接呼んでいた間は、空の HOME と 5 設定がある HOME のどちらでも生き残り、床を通した
  後は、3 つの HOME のすべてで自己確認だけが assertion で落とす。`GIT_CONFIG_NOSYSTEM` を立てる変異は、単独
  でも、`GIT_CONFIG_NOSYSTEM` の抜け (exitplan-review は定数と `init_repo`、post-implementation-review は helper)
  と組にしても生き残っていて、今は `TestTheSystemMarkerIsLive` が落とす (post-implementation-review の定数の
  抜けとの組は、定数の床が `isolate_git_config` を直接呼ぶので、前から定数の床が落としていた)。
  fixture を指す `GIT_CONFIG_GLOBAL` (exitplan-review) と止める側の
  `GIT_CONFIG_COUNT` (両 suite) は、`init_repo` / helper が同じ値を外す変異と組にして生き残っていて、今は
  `TestTheIsolatedEnvStopsNothing` が落とす。exitplan-review の床の問い合わせの道具に、fixture を指す
  `GIT_CONFIG_GLOBAL` / 止める側の `GIT_CONFIG_COUNT` を足し、`init_repo` が同じ値を外す組も、問い合わせを
  `query_git` に寄せる前は生き残り (問い合わせの道具が床だけのもので、自己確認はそれを通らなかった)、寄せた
  後は `TestTheIsolatedEnvStopsNothing` が落とす (`GIT_CONFIG_NOSYSTEM` を足す組は、次の項の前提が落とす)。
  自己確認は当てる側を呼ばずに床だけを見るので、定数・`init_repo`・helper だけを壊す変異と、
  `isolate_git_config` が止める側の値を持つ組 (上の項) の落ち方は変わらない (helper が
  `GIT_CONFIG_NOSYSTEM` を渡さない変異は、今も helper の床の 2 件だけが落とす)
- exitplan-review の system の床に、目印が問い合わせの時点で読める前提を足した。次の組は、前提を足す前は
  生き残り、足した後はこの前提が assertion で落とす: 床の HOME を問い合わせの前に消す変異と、`init_repo` /
  定数の `GIT_CONFIG_NOSYSTEM` の抜けの組。問い合わせの道具が `GIT_CONFIG_NOSYSTEM` を足す変異と、
  `init_repo` の抜けの組。床の HOME を消す変異は、単独でもこの前提が落とす。自己確認も同じ床を通すように
  なったので、床の HOME を消す変異 (単独と組の両方) は `TestTheSystemMarkerIsLive` も落とす
- 除外ファイルの床の前提を、床の env の `XDG_CONFIG_HOME` で組んだ: 床 (`setUp`) が `XDG_CONFIG_HOME` を
  置いた先に向けない変異は、単独でも、`HookTestCase` / `GitScanTestCase` が `XDG_CONFIG_HOME` を外す変異と
  組にしても、前提が置いた先を明示していた間は、外側の env が空でない `XDG_CONFIG_HOME` を明示している
  環境 (例: `$HOME/.config`) で 3 つとも生き残り、床の XDG で組んだ後は、具体クラス 3 つの前提が
  assertion で落とす。定数・基底クラス 3 つから `XDG_CONFIG_HOME` を外す変異と、定数の `XDG_CONFIG_HOME` が
  空になる変異の落ち方は変わらない
- 外側の env に `GIT_CONFIG_NOSYSTEM` と `GIT_CONFIG_GLOBAL` を置いても、基底クラス・定数・helper の変異は
  落ちる。hook が起動する git の床の `setUp` が外側の値を外す処理を消すと、外側の `GIT_CONFIG_NOSYSTEM` が
  床に残り、床の自己確認が落とす (自己確認を足す前は、基底クラスの変異が素通りしていた)。
  `isolate_git_config` の同じ処理を消すと、外側の `GIT_CONFIG_NOSYSTEM` を `TestTheSystemMarkerIsLive` が
  落とす。定数の 4 設定を見る床は、外側の env に `GIT_CONFIG_PARAMETERS` (`gc.auto=0`) があっても、定数から
  `gc.auto` を消す変異を落とす (床の先頭で外側の `GIT_CONFIG_*` を外す前は、このテストが素通りしていた)
- suite 全体 (4 つ。各 suite の親ディレクトリで `python3 -m unittest discover tests`): `_common` 170 件、
  exitplan-review 91 件 (3 件増)、explore-parallel 88 件、post-implementation-review 462 件 (19 件増)、
  すべて OK。テストの削除・統合は無い。`~/.config/git/ignore` に `.env` がある HOME でも、`.env` を使う
  3 つのテストファイル (`test_gitscan` / `test_review_set` / `test_stop_flow`、175 件) が OK

## 0.12.3

**テスト整理 (挙動の変更なし)。テストの tearDown が偶発的に `Directory not empty` で
落ちる CI の flaky を直した (patch bump)。** hook・`hooks.json`・README の挙動は変わらない。

### テスト: テストが作る git repo で自動 gc / maintenance を止めた

CI (git 2.55) で `post-implementation-review` の suite が、tearDown の tempdir 後始末で
`OSError: [Errno 39] Directory not empty: '.../repo/.git/objects/pack'` を出して落ちることが
あった (同じ commit の再実行や、別の Python 版の job では通る偶発的な失敗)。

原因は git の自動 maintenance。`git commit` / `merge` / `fetch` は終わりに
`git maintenance run --auto --detach` を起動する。git 2.55 は auto maintenance の既定の戦略が
geometric で (`builtin/gc.c` の `initialize_task_config`)、`.git/objects/17` に loose object が
2 件以上あると (loose object 数の見積もり = `objects/17` の件数 × 256 が、しきい値 100 を
256 単位に切り上げた 256 を超えると) 小さな repo でも repack を起動する。
`--detach` は repack の自動条件を判定する前に背景へ切り離すため、commit が戻った後も背景で
`.git/objects/pack` に書き続け、その最中に tempdir の後始末が走ると競合する。object の hash
次第なので偶発的で、git 2.50 は戦略が gc でしきい値 (約 6700 個) も高く、同じ条件でも
起きない (gc 戦略が既定の版 (2.50 など) で流すだけでは気付けない)。

テストが作る repo と、hook が起動する git の両方に、次の 2 本で止める設定を渡すようにした
(`HERMETIC_GIT_ENV`)。そもそも自動 maintenance を起動せず、何かが走っても背景へ切り離さない。

- env の `GIT_CONFIG_COUNT` (git 2.31 以上): `maintenance.auto=false` / `maintenance.autoDetach=false` /
  `gc.auto=0` / `gc.autoDetach=false`。repo 自身の config より優先される。env にしたのは、
  テストと hook が起動する git (子として起動される `pull` の fetch / merge を含む) に一括で
  効かせるため
- `GIT_CONFIG_GLOBAL` が指す `tests/hermetic.gitconfig`: 同じ 4 設定と `receive.autogc=false`。
  global config として git に読ませるのはこの file だけで、開発者の `~/.gitconfig` を読ませない
  ことは従来の `/dev/null` と変わらない

例外は `git push` の受け側。ローカルの path へ送るとき、git は `receive-pack` を repo 用の env を
外して起動するので、env の設定は届かない (実測: env だけでは、origin 側に設定が無いと
`receive-pack` が自動 maintenance を起動する)。外されない `GIT_CONFIG_GLOBAL` の fixture がそこへ
届くので、`git init --bare` を直接呼んだ bare repo でも止まる。push 先の bare repo を作る
`init_bare_origin` は、同じ設定を repo 自身の config にも書く二重の備え。

- `post-implementation-review/tests/_testutil.py`: `HERMETIC_GIT_ENV` に上の 4 設定を追加し、
  `GIT_CONFIG_GLOBAL` を `/dev/null` から fixture (`tests/hermetic.gitconfig`) に変えた。
  `git()` ヘルパーも毎回この env を足すので、env を patch していないテストクラスが
  `init_repo` を呼んでも止まる。push 先の bare repo を作る `init_bare_origin` を足し、
  `test_commit_flow.py` / `test_stop_flow.py` の 2 箇所をこれに置き換えた。`test_commit_flow.py` で
  自前の `subprocess` から git を呼ぶ 2 箇所 (`revert` / `merge`) も、クラスの env patch に頼らず
  env に `HERMETIC_GIT_ENV` を入れた
- `exitplan-review/tests/_testutil.py` と `tests/hermetic.gitconfig`: 同じ定数と fixture (意図した複製)。
  この suite の `init_repo` は `git init` だけで commit しないが、repo を作るヘルパーの扱いを揃えた
- `explore-parallel` / `_common`: git repo を作るヘルパーが無く、対応なし
- 床: 各 suite の `tests/test_hermetic_env.py`。期待値は `_testutil` とは別のリテラル
  (定数から導くと、1 項目消えても期待値ごと消えて通るため)
  - 挙動 (post-implementation-review): `GIT_TRACE2_EVENT` で git の子プロセスの起動を数える。
    env を patch していない状態の `init_repo` と、`init_bare_origin` を通らずに作った bare repo への
    `push` (受け側の `receive-pack` まで trace に載ることを前提として確かめる) で、maintenance /
    gc の起動が 0 件であること。さらに global の fixture を外し、helper が渡す `GIT_CONFIG_COUNT`
    だけでも 0 件であること (helper が `GIT_CONFIG_COUNT` を渡し損ねても fixture が埋めて通る、を防ぐ)。
    設定値を問い合わせるだけの床は、`init_repo` の commit だけが env を持たずに起動されても、
    問い合わせの側が env を足し直すので気付けない。「patch していない」状態は、`GIT_CONFIG_*` を外す
    だけでなく global / system の config も空にして作る (開発者の `~/.gitconfig` に
    `maintenance.auto=false` があると、迂回した git も起動せず、床が黙って通る)
  - 出どころ別 (両 suite): env の 4 設定は 1 項目ずつ `git config --get`、global の fixture は
    `git config --global --list` の完全一致 (5 設定だけを持つこと。余計な設定が増えると、git を起動する
    全テストに効く)。2 本は同じ値を持つので、有効値だけを見る床は、片方が欠けてももう片方が埋めて
    通る (実測: 旧い床は、fixture がある状態で env の設定を欠いても通った)。exitplan-review は
    `init_repo` が実際に git へ渡した env を、`subprocess.run` を包んで捕まえて見る
  - bare repo 自身の config (`--local`)、hook が起動する git (`gitscan._git`。global / system を
    空にして見る)

確認: git 2.50 では自動条件が満たされず元の失敗は再現しないため、(1) 設定が git に見えている
こと、(2) 条件を強制した repo (`gc.auto=1` と、id が `17` で始まる loose object 2 件) で
`git commit` が `maintenance` / `gc` を起動しなくなること、(3) `commit` / `merge` / `fetch` /
`pull` / `push` / worktree / submodule を使う 4 つのテストクラスで、修正前後に起動された
`maintenance` / `gc` の数が 71 回から 0 回になること (起動元になりうるコマンドの数は同じ) を、
対照つきで確かめた。(3) で、env だけで止めた中間版は 9 回が残り、すべて `push` の受け側だったので
上の例外 (global の fixture と `init_bare_origin`) を足した。最終版は post-implementation-review の
suite 全体 (443 件) を trace 付きで流し、`maintenance` / `gc` などの子の起動が 0 件で、`receive-pack` を
含むすべての git プロセスが `maintenance.auto=false` を見ていることも確かめた。

床の各テストは、対応する実装を壊した scratch コピーで、`errors=` ではなく assertion の失敗
(`failures=`) になることを確かめた: `init_repo` の commit が env を持たずに起動される / helper が
`GIT_CONFIG_COUNT` だけを渡さない / `GIT_CONFIG_GLOBAL` を `/dev/null` に戻す・外す / env の設定を
1 つ外す・件数を 1 つ少なく数える / fixture の設定を 1 つ外す・余計な設定や重複を足す /
`init_bare_origin` が設定を書かない。結果が実行者の global config に左右されないことも、HOME が空の
場合と、`~/.gitconfig` に `maintenance.auto=false` がある場合 (5 設定すべてがある場合を含む) の
どれでも同じ結果になることで確かめた。

## 0.12.2

### Fixed

- `hooks/hooks.json` の `${CLAUDE_PLUGIN_ROOT}` をダブルクォートで囲んだ。plugin の
  配置パスに空白が含まれると、コマンドが複数の語に分かれて hook が起動できなくなるため
  (Claude Code 2.1.281 の `claude plugin validate` が warning を出すようになった)。README 等の
  コマンド例も同じ形に揃えた。挙動の変更は無い

## 0.12.1

**commit レビューの混在 batch (重複抑止パス + 新規パス) で全 backend が失敗した
とき、重複抑止パスが pending に残り続けるバグの修正 (patch bump)。**

内部バックログの follow-up で判明: 同じ窓に「Stop がレビュー済みの内容のパス
(重複抑止で送らない)」と「新規パス (送る)」が混在すると `batch.sections` が
非空になり、重複抑止パスだけの窓で行っている即時 settle (pending から外す) を
通らずに `_send_commit_review` / `_deliver_commit_review` へ進む。その状態で
全 backend が失敗すると `_deliver_commit_review` の失敗分岐は state を一切
触らずに返っていたため、重複抑止パスが pending に残り続け、次の Stop が
「差分が空で取得できませんでした」と誤通知していた (実際にはレビュー済み・
commit 済みで、送信範囲そのものには影響しない)。

`_deliver_commit_review` の「全 backend 失敗」分岐で `sent.deduplicated` だけを
`_settle_commit_review` に通すよう修正した。送った側 (`sent.sent_rels`) は
従来どおり pending に残し、次の Stop に委ねる (B3 の設計は維持)。送信そのものが
例外で落ちる分岐 (`_deliver_commit_review` に到達しない) も同じ症状を残すため、
マージ前レビューの指摘を受けて同様に重複抑止パスだけを settle するようにした。
回帰テストは `tests/test_commit_flow.py::TestStateOnFailure` の
`test_mixed_batch_all_backends_failing_settles_only_deduplicated_paths` と
`test_mixed_batch_send_exception_settles_only_deduplicated_paths`。

**state 整理の比較基準を HEAD からレビューした commit に変更** (PR レビューの P1)。
整理 (`_settle_commit_review`) は「もう HEAD と差が無いパス」を pending から
外していたが、backend の待ち時間中に同じセッションの別 Bash が同じパスを
編集して commit すると、そのパスは HEAD と差が無いので外れていた。割り込んだ
窓は cursor lock が取れずに commit レビューを見送り (その旨は通知される)、
パスは pending に積まれるが、ここで外れるため**後続の Stop でもレビュー・通知
されない** (未レビューの commit 内容の取りこぼし)。これは本 patch で足した
2 分岐だけでなく、0.12.0 からある成功経路 (送った側 + 重複抑止パスの整理) にも
同じ形で存在した。比較の基準を窓の最後の commit (レビューした内容) に変え、
作業ツリーの内容がそれと同じパスだけを外すようにした (`gitscan.changed_vs_commit`、
git 呼び出しは 1 回のままで hook timeout 予算は不変)。HEAD が進んでいても、
そのパスの内容がレビューした commit と同じなら従来どおり外す。既知の限界:
待ち時間中に「変更して commit し、内容を元に戻す」と外れる (取りこぼすのは
中間 commit だけで、最終内容はレビュー済みと同一)。回帰テストは
`TestSettleAgainstReviewedCommit` (全 backend 失敗 / 送信例外 / 成功経路 /
無関係な commit では巻き込まない の 4 件)。

## 0.12.0

**外部レビュー backend を registry 化して差分レビューの送信先を選べるようにし、
あわせて commit 単位のレビューを追加した。挙動変更を含むため minor bump。**

> **既定の送信先は変わらない。** 差分レビューは `cursor` のみ、プランレビューは
> `cursor` + `codex` で 0.11.0 と同じ。**アップグレードしただけで新しい送信先が
> 増えることはない**。送信先を増やすのは `EXTERNAL_AI_POST_REVIEW_BACKENDS` を
> 自分で書いたときだけで、その床はテストで固定してある
> (`post-implementation-review/tests/test_selection.py::TestDefaultDestination`)。

### backend registry (`hooks/_common/backends/`)

外部 AI CLI の「存在確認 / 起動 / 結果の分類」を 1 か所にまとめた。これまでは
`exitplan-review/cursor.py` と `post-implementation-review/cursor.py` が同じ起動処理を
別々に持っており、backend を 1 つ足すとレビュー系 hook の数だけ実装が増える形だった。

| 属性 | 役割 |
|---|---|
| `NAME` | 設定 (env) で書く名前 |
| `is_available(deadline=None)` | その CLI を起動できるか (検出 probe の締切を渡せる) |
| `run(prompt_text, *, cwd, timeout)` | 1 回起動し `ok` / `failed` / `limit` に分類した `Result` を返す |

- **cursor の存在確認は `_common/cursorcli.py` の既存ロジックをそのまま使う**
  (候補順 `cursor-agent` → `cursor`、`--version` probe の 3 値判定、キャッシュの所有者
  検査)。registry 側に別実装を持たせると、汎用名 `agent` が候補に戻る・IDE ランチャーの
  除外が緩むといった形で**送信先が増える方向**に倒れうるため、検出は 1 か所に保つ
  (`explore-parallel` も同じ検出を使い続ける)
- **`limit` (利用上限) は推測で作らない。** cursor / codex いずれも上限到達時の実際の
  出力 (終了コード・文言) を実機で確認できていないため、`from_captured()` は `limit` を
  返さず**分からないものは `failed` に倒す**。推測でパターンを書くと、正常なレビュー
  本文に「limit」「quota」等の語が含まれるだけで**取得済みのレビューを捨てて別の
  backend へ送り直す** (送信量が倍になる) 方向に壊れる。上限文言を実機で確認できた
  backend から `run()` 側で返すようにする (`tests/test_backends.py::
  TestResultClassification::test_limit_is_never_guessed_from_output`)
- **registry に backend を足しても送信先は増えない。** どれに送るかは各 hook が明示
  列挙する (プランレビュー = `exitplan-review/__main__.py` の `REVIEWERS`、差分レビュー
  = `post-implementation-review/selection.py` の `DEFAULT_BACKENDS`)
- **`exitplan-review` の挙動は不変**。cursor + codex の並列実行・`EXTERNAL_AI_PLAN_
  REVIEW_REVIEWERS` による選択・timeout・起動 argv (`--mode plan` /
  `exec -s read-only --ephemeral -`) はすべて 0.11.0 のまま。既存 86 テストが無改変で
  通ることで固定している。レビュアーの絞り込みだけ `backends.select()` に寄せた
  (「事前チェックと実行で別々に集合を計算しない」という制約が差分レビュー側と同じもの
  だったため)

### 差分レビュー: 送信先の選択とフォールバック

Codex の利用上限で外部レビューが止まった実例が複数あり、**backend が 1 つ落ちると
外部レビューそのものが消える**状態だった。候補を列挙できるようにし、落ちたら次へ
回せるようにする。

| 変数 | 既定 | 意味 |
|---|---|---|
| `EXTERNAL_AI_POST_REVIEW_BACKENDS` | `cursor` | 送信先の候補をカンマ区切りで列挙 (`cursor` / `codex`) |
| `EXTERNAL_AI_POST_REVIEW_STRATEGY` | 候補 1 つなら `fixed` / 2 つ以上なら `alternate` | 候補の中からどれを先に試すか |

戦略は `fixed` (列挙順の先頭) / `available` (今使えるものを先に) / `alternate`
(このセッションで前回レビューを返した backend 以外を先に) / `random`。
**`all` (同時送信) は提供しない** — 差分レビューは Stop のたびに走るので、同時送信は
送信量と課金を backend の数だけ倍にする (プランレビューと違い回数上限も無い)。

- **フォールバックは列挙した集合の中だけ**。未知の名前は無視して `systemMessage` で
  通知する (既定の全件へ fallback しない — タイプミス 1 つで外したはずの backend が
  黙って走るのは送信先が増える方向)
- **合計の待ち時間は 0.11.0 と同じ上限を超えない**。2 つ目以降は「その backend の
  timeout + 停止処理の猶予」が残り予算に収まるときだけ起動するので、1 回の Stop が
  レビューに費やす時間は `MAX_TIMEOUT_SEC + 3 × KILL_GRACE_SEC` (= 615 秒) のまま。
  `hooks.json` の Stop timeout (690 秒) の予算計算も変えていない。
  帰結として**第一候補が timeout いっぱい待って失敗した場合は次へ回らない**
  (既定 300 秒なら 315 + 300 + 15 > 600)。フォールバックが効くのは「候補が速く失敗した
  とき」(未インストール / 即エラー / 利用上限) で、そこがこの機能の狙いでもある
- 全滅したターンは 0.11.0 と同じく**何も送らず pending に戻す**
- `alternate` のための「前回の backend」は state に **1 値だけ**持つ
  (`last_backend`)。パス単位の記録も「レビュー済み hunk」の重複除去 state も作らない。
  記録するのは**実際にレビュー結果を返した** backend だけで、失敗した backend は
  記録しない
- **どの backend に何 (パス名とバイト数) を送ったかを hooklog に残す**。フォールバック
  した場合は起動ごとに記録するので、送信先ごとの送信内容を後から追える (レビュー本文も
  diff 本文も書かない)。`systemMessage` にも `cursor=失敗, codex=完了` の形で並ぶ
- レビュー本文のヘッダに backend 名を出すようにした
  (`## 実装直後レビュー結果 (Codex, 差分レビュー)`)。同じセッションで送信先が変わりうる
  ので、どの目で見た指摘かが分からないと 2 回目の指摘を 1 回目の焼き直しと区別できない
- **設定は環境変数のみ**。プロジェクト側の設定ファイルを読む経路は作らない — clone して
  きた repo が「この repo では差分を外部サービス X にも送る」と宣言できてしまうため
- codex 用の差分レビュープロンプト (`prompts/post-implementation-codex.md`) を追加した。
  観点も出力形式 (5 項目 + `REVIEW_CLEAN` sentinel) も cursor 用と同じにしてある —
  どちらが返した結果でも sentinel 判定と本文の組み立てがそのまま効くようにするため。
  timeout のつまみ (`EXTERNAL_AI_POST_REVIEW_TIMEOUT`) と上限 (600 秒) も cursor と共有する

### 内部: TTL と予算の導出元を「全 backend の上限の最大」に変えた

`state.IN_FLIGHT_TTL_SEC` と Stop の hook timeout 予算は cursor 単体の
`MAX_TIMEOUT_SEC` から導出していた。TTL は**どの backend を選んだセッションでも同じ値**
でなければならず (下回ると正常に走っている in-flight を別セッションが横取りする)、
cursor だけを見ていると上限の違う backend が現れた時点で横取りが起きる。
`selection.MAX_TOTAL_TIMEOUT_SEC` (全 backend の上限の最大) から導出する形に変えた
(現状は cursor / codex とも 600 秒なので値は 900 秒のまま)。

### 内部: テストが実機の外部 AI CLI を起動しうる経路を塞いだ

`post-implementation-review/tests/test_posix_guard.py` は `sys.modules` から hook の
モジュールを**名前で列挙して**外していた。0.12.0 で `selection` が増えたことで列挙が
漏れ、古い `selection` が古い `cursor` への参照を抱えたまま残り、後続テストが
`sys.modules["cursor"]` に当てた patch を素通りして**本物の cursor CLI を起動しかけた**
(全 suite が hang して発覚)。パッケージディレクトリ由来のモジュールを機械的に全部
落とす形にしたので、モジュールが増えてもこの列挙を直す必要が無い。

### commit 単位レビュー (`PostToolUse(Bash)`)

Stop は「未 commit の差分」しか見られない。変更を記録してから Stop までの間に
commit すると `git diff HEAD` が空になり、0.8.0 以降は「差分が空で取得できません
でした」と報告するだけだった (復元を試みた設計が 2 回とも他人の内容を送ってしまい
撤去された経緯は下の 0.9.0 / 0.11.0 の節と README を参照)。**commit そのものを
レビュー単位にすれば、復元も「誰が書いたか」の推定も要らない。**

**送信範囲の不変条件は「等価性」で書く (I1')。**

> commit レビューが外部へ送る差分は、**その Bash の直前に Stop が来ていたら Stop
> 経路が送っていた差分 (`git diff HEAD -- <path>`) と同一**でなければならない。
> 同一だと示せないパスは内容を送らず、ファイル名だけを通知する。

「どの git 操作なら安全か」を列挙する形は採らない。`git merge --squash` /
`git cherry-pick -n` / `git checkout <ref> -- <path>` / `git restore --source` /
`git stash pop` / `git apply` は **`logs/HEAD` に 1 行も書かず**に index や作業ツリーへ
他人の内容を入れ、続く `git commit` は素の `commit:` 行にしか見えない (2026-09-20 実測)。
`git reset --soft <過去>` → `git commit` も `old..new` を squash 範囲全体に広げる。
**操作の種類から内容の来歴を推論する経路は列挙が終わらない** ので、Stop 経路の露出を
上限に取り、それを 1 バイトも超えないことを示す形にした。

**等価性の証明を stat と `git diff HEAD` だけに乗せない。** どちらも代理判定で、
それぞれ独立に偽になる: `(size, mtime_ns)` は `touch -r` / `cp -p` で復元でき、
`git diff HEAD` は `assume-unchanged` / `skip-worktree` のエントリで作業ツリーを
見ない (= index に置かれた他人の版が commit されても「空」になる)。そこで
**commit された blob のバイトを、編集ツールが書いた直後に控えておいた内容の指紋と
突き合わせる**条件を最後の砦に置いた。これは代理ではなく「送る差分の新しい側 =
このセッションのツールが書いたバイト列」を直接示すので、stat の突合と index の
タグ判定が両方とも破れても他人の内容は出ない。

> **0.11.0 で撤去した「内容指紋による復元」とは別物。** あれは指紋の一致を根拠に
> **基点を過去の commit へ探しに行く**案で、内容を変えない編集をすると無関係な
> 過去の commit が基点になった。今回は基点を reflog の窓で固定したままで、指紋は
> **新しい側の内容の同定**にしか使わない。同じ攻撃 (同一内容の書き込み + 無関係な
> 過去 commit) を commit 経路でも床テストにしてある。

- **commit の検出に Bash のコマンド文字列は解析しない。** `PreToolUse(Bash)` で
  その作業ツリーの HEAD reflog ファイル (`git rev-parse --git-path logs/HEAD`) の
  **バイト長と HEAD の SHA** を控え、`PostToolUse(Bash)` で「その位置より後ろに
  追記された行」だけを読む。`sh -c` / alias / スクリプト / `make release` の内側の
  commit も、コマンド文字列に `git commit` が現れない限り解析では拾えない
- **窓の条件 (満たさなければ窓ごと何も送らない)**
  - 追記された行が `commit: ` / `commit (amend): ` / `commit (initial): ` だけで
    構成される。それ以外で ref を動かす行 (`reset` / `merge` / `rebase` / `pull` /
    `cherry-pick` / `revert` / `switch`、および conflict 解決後の `commit (merge): ` /
    `commit (cherry-pick): `) が 1 行でもあれば窓を捨てる。ref を動かさない行
    (`checkout -b` 等) は無視する
  - 行が連鎖している (先頭行の `<old>` が pre の HEAD、以降は `old_i == new_{i-1}`)
  - `PreToolUse(Bash)` の `git status` スナップショットがある
  - `reflog.py` の fail-closed (pre 欠落 / 読めない / 短縮 / parse 不能 / 追記バイト
    上限 / commit 数上限)
- **パスの条件 (全て満たすパスだけ内容を送る)**
  - このセッションの **pending ∪ in-flight** にある。**`reviewed` は含めない** —
    `reviewed` は「過去に一度でも編集した」セッション全履歴で、Stop 経路では再送抑止に
    しか使っておらず送信許可ではない。ここに入れると「一度編集したパスは以後ずっと誰が
    書いた内容でも送ってよい」に昇格してしまう
  - 窓を開いた時点の `git status` に載っている (= その時点で未 commit の変更があった)
  - `(size, mtime_ns, ctime_ns)` が窓の開始時点と現在で一致する (窓の間に書き換わって
    いない)。**これは代理変数**で、内容が同じことの証明ではない (下の「既知の限界」)
  - index のタグが通常 (`git ls-files -v` が `H`)。`assume-unchanged` /
    `skip-worktree` / unmerged のエントリでは次の `git diff HEAD` が作業ツリーを
    見ないため
  - commit 後に `git diff HEAD -- <path>` が空 (作業ツリーの内容がそのまま commit
    された = 部分 commit ではない)
  - **commit された blob の生バイトの sha256 が、編集ツール (Write / Edit /
    NotebookEdit) が最後に書いた内容の指紋と一致する**。これだけは代理判定ではなく
    「送る差分の新しい側 = このセッションのツールが書いたバイト列」を直接示す
  - **Stop が既にレビューした内容ではない** (同じ差分の hash が `reviewed` に無い)
  - 既存の除外規則 (別名・symlink 込み) と予算 (`MAX_REVIEW_PATHS` / `MAX_DIFF_BYTES` /
    `MAX_FILE_DIFF_BYTES`) を通る
- **送る差分は窓全体で 1 本** (`窓を開いた時点の HEAD`..`最後の <new>`)。commit ごとに
  分けると上の等価性が成り立たないため。`--amend` も窓を開いた時点の HEAD が基点に
  なるので**増分だけ**が出る。窓を開いた時点で HEAD が無ければ空ツリーが基点
- **内容の指紋は `PostToolUse(Write/Edit/NotebookEdit)` で取る** (書かれた直後の生
  バイトの sha256)。この経路は **git を呼ばない**まま維持していて、増分は 4 KiB の
  ファイルで +0.2 ms、上限の 1 MiB でも +0.7 ms (計測条件は
  `hooks/post-implementation-review/CLAUDE.md` の表)。1 MiB 超 / 読めない /
  通常ファイルでないものは指紋なし = そのパスは内容を送らない。Bash がその
  ファイルを書き換えたら指紋を捨てる
- 送らなかったパスは**理由別にファイル名だけ**を `systemMessage` で通知する
  (未レビューの変更として記録が無い / 窓を開いた時点の変更と一致しない / 部分 commit /
  commit された内容がこのセッションのツールが最後に書いた内容と一致しない / 除外 /
  予算)。通知文は固定文言 + ファイル名で、内容は出さない
- **配信は同期 `PostToolUse` の `hookSpecificOutput.additionalContext`** (指摘なしの
  ときは Claude 向けの出力なし)。公式 Hooks reference は PostToolUse の
  `additionalContext` / `decision: "block"` の `reason` をどちらも「ツール結果の隣に
  入る」と定めている。**Claude Code 2.1.278 の nested セッションで実測**: メインの
  commit ではメインに届き、隔離した作業ツリーで動くサブエージェントの commit では
  **そのサブエージェントにだけ**届いて親には伝播しない。送信本文は該当ファイルの
  差分だけで、Stop の誤通知も出なかった (公式 docs には subagent 宛の明記が無いので、
  CLI の版が変わったら再確認する)。`EXTERNAL_AI_POST_REVIEW_MODE` は Stop と同じつまみを共有する
  (`auto` の版数 fail-closed の下限 2.1.163 は公式 changelog では Stop / SubagentStop
  向けの記載で、PostToolUse 側の下限は公式に記載が無い。**そのまま流用して保守側に
  倒している** — PostToolUse では `block` も「reason をツール結果の隣に添える」だけで
  ツールを止めないので、どちらに倒れても失うものが無い)
- **backend から指摘を受け取った後は必ず配信する。** state 整理 (`pending` の掃除・
  backend 名の記録) で例外が出ても指摘は捨てない。送信**前**の例外は従来どおり
  「送らない」に倒す
- **レビュー成功後、送ったパスのうち `git diff HEAD` が空のままのものを pending から
  外す** (Stop に「取得できませんでした」と誤通知させないため)。レビューの待ち時間の
  間に再編集されたパスは pending に残して Stop に続きを見せる。**全 backend が失敗した
  ときは state を触らない**
- **`git commit -a` が巻き込んだ他人の作業ツリー変更を pending に積まない。**
  commit のあった窓では「`git status` から消えただけで、このセッションの記録にも無い」
  パスを積まないので、「送らない」と通知したパスが**次の窓で送信許可になる**ことがない
- `EXTERNAL_AI_POST_REVIEW_COMMIT=0` で commit レビューだけを切れる
  (`EXTERNAL_AI_POST_REVIEW=0` / `..._BASH_TRACKING=0` でも止まる)
- `hooks.json` の `PostToolUse` matcher を `Write|Edit|NotebookEdit` (timeout 10 秒の
  まま) と `Bash` (720 秒) に分けた。`PreToolUse(Bash)` は reflog の起点を取る
  `rev-parse` が 1 回増えたので 10 → 15 秒。**commit を含まない Bash の実測の増分は
  1 回あたり約 +10 ms** (pre-tool +9 ms / post-tool +0.5 ms)、**編集ツール 1 回の
  増分は指紋の計算ぶんで 1 MiB でも +0.7 ms** (詳細は
  `hooks/post-implementation-review/CLAUDE.md` の計測表)。commit を**含む** Bash では
  `git ls-files -v` 1 回と `git cat-file --batch-check` / `--batch` 各 1 回が増え、
  最悪ケースの積み上げは 720 秒の hook timeout に収まる
  (`tests/test_review_set.py::TestTimeoutBudgets`)

既知の限界 (README にも記載):

- **同じ Bash の中で編集して commit したパス** (`sed -i ... && git commit -am`)、
  pre-commit フックが書き換えたパス、`git add -p` の部分 commit、`reset --soft` での
  squash、rebase / merge を含む Bash は commit レビューの対象外 — **ファイル名の通知
  だけ**になる。Stop の「取得できませんでした」通知と合わせて、レビューされなかった
  事実は可視化される
- 巨大な作業ツリーで `git status` が予算内に終わらない環境では commit レビューが効かない
  (窓を開いた時点の状態を突き合わせられないため)
- Bash 以外 (IDE・別ターミナル) の commit は拾わない (従来どおり Stop の
  「取得できませんでした」になる)
- **root 配下の入れ子の作業ツリー / git リポジトリ / submodule** (`git worktree add`
  したもの、サブディレクトリの `git init`、`git submodule add` したもの) の中のファイルは、外側を cwd にしたセッションからは
  レビュー対象外にした。中身は別リポジトリの変更で root 基準の `git diff HEAD` には
  最初から出ないため、pending に積まれると**毎ターン「差分が空で取得できませんでした」を
  出し続けていた** (内容は送っていない)。`git status` 側では `dir/` エントリとして
  既に捨てていたが、Write / Edit は絶対パスをそのまま積むのでこの経路を通らなかった。
  判定は「root とファイルの間のどこかの親に `.git` があるか」だけで git は呼ばない。
  その作業ツリーを cwd にしたセッション / サブエージェントの編集と commit は、
  そちら側の hook が従来どおりレビューする
- **編集ツールを通っていない内容は送らない** (指紋が無いため)。`sed -i` / フォーマッタ /
  conflict の解決 / `git stash pop` などで作業ツリーへ入った内容、および**削除の
  commit** (blob が無い) が該当する — ファイル名の通知だけになる。「前の Bash で
  他人の内容が pending のパスに入り、次の Bash で commit する」形もここで止まる
  (0.11.0 の Stop はこれを送るので、**0.11.0 より狭い**)
- **clean/smudge フィルタや `core.autocrlf` で blob と作業ツリーのバイトが食い違う
  repo** では指紋が常に一致せず、commit レビューは内容を送らない (通知のみ)。
  **1 MiB を超えるファイル**も同じ
- **窓の間に書き換わっていないかの突合は代理変数**。`(size, mtime_ns)` は `touch -r` /
  `cp -p` / `rsync -t` / `tar -xp` で復元できるので `ctime_ns` を足したが、**粒度の
  粗いファイルシステム** (HFS+ / exFAT / 一部の bind mount) では同一秒内の書き換えを
  閉じられない。**index のタグの判定も git の `ls-files -v` の出力に依存する**。
  どちらが破れても内容の指紋が残る (それが最後の砦) という構造にしてある
- `EXTERNAL_AI_POST_REVIEW_COOLDOWN_SEC` を設定していると、その間の commit は
  レビューされない (窓は 1 回きりで次に回らない)。見送ったことは `systemMessage` に出す。
  1 回の Bash の commit が上限 (5 件) を超えた場合、**同じ作業ツリーで別のレビューが
  走っていてロックを取れなかった場合**も同様に 1 行通知して見送る
- 2 つの Bash の窓が重なると、後から `PostToolUse` が走った側が「未レビューの変更と
  して記録が無い」と誤通知することがある (先に走った側が pending を整理済みのため)。
  **送信範囲は広がらない** (むしろ狭い) が、通知は実態とずれる
- **窓が信用できなかった場合 (`reset` / `merge` が混ざった等)、その窓で `git status`
  から消えたパスは名前がどこにも出ない** (窓レベルの 1 行だけ)。0.11.0 なら Stop が
  「差分が空で取得できませんでした」と名前を出していた分が減る。送信範囲は狭い側の
  変化だが、「黙って消える」を潰すという趣旨からは後退している
- Stop で見た行が後で commit されても、**内容が変わっていなければ再送しない**。
  Stop 後に内容が変わったパスだけが 2 回目のレビューに載る。backend を 2 つ以上
  設定していれば `alternate` で別の目のクロスチェックになる
- commit のたびに最長でレビュー timeout ぶん待つ

## 0.11.0

**内部バックログの精査分 2 件 (Explore 並走の同時起動数と注入量の上限 / cursor CLI
検出の堅牢化)。挙動変更を含むため minor bump。**

### explore-parallel: 同時起動数と注入バイト数に上限を入れた

Claude は **1 メッセージで複数の Explore を並列起動する**のが通常で、0.10.0 までは
`pre` が `tool_use_id` ごとに無条件で cursor を起動していた。並列起動された本数だけ
cursor agent が同時に走り (CPU・Cursor の利用量)、`additionalContext` への注入も
本数 × 8000 バイトだけ積まれる。post-implementation-review 側の cursor 直列化
(cwd 単位の flock) に相当する制限がこの hook には無かった。

| 変数 | 既定 | 効果 |
|---|---|---|
| `EXTERNAL_AI_EXPLORE_MAX_CONCURRENT` | `2` | 同時に走らせるアナライザの上限 |
| `EXTERNAL_AI_EXPLORE_MAX_RESULT_BYTES` | `8000` | 1 アナライザの結果として注入するバイト数の上限 |

- **「同時に走る本数 × 1 結果あたりの上限」が 1 度に注入されうる量の頭打ち**になる
  (既定で ≒ 16KB)。結果を持てるのは起動できたアナライザだけなので、同時に生きている
  本数がそのまま注入量の上限として効く。**1 ターンの合計の上限ではない**: アナライザが
  1 本終わると枠が空くので、同じターン中に起動と完了を繰り返せば完了した本数分だけ
  積まれる。注入側に「ターン単位の合計バイト数」の台帳を持たせる案は採らなかった —
  hook payload に「ターン」を一意に表す ID が無く時間窓で近似するしかないうえ、既に
  走り終えた (課金済みの) 結果を捨てる形になるため。上限は使う前に効かせる
- **上限はセッション単位ではなくユーザー・マシン単位**。数え上げは
  `$TMPDIR/explore-parallel/` 全体を見るので、`$TMPDIR` を共有する同一ユーザーの全
  セッションで枠が 1 つ (並列セッションでは先に取ったほうが他を飢餓させる)。CPU /
  利用量を抑える狙いからはマシン単位が正しいのでそのままにし、挙動として文書化した
- **上限で落としたときは `systemMessage` を 1 行出す**。stderr は exit 0 の hook では
  debug log にしか出ないため、それだけだと利用者が「補助調査が付かなかった」ことを
  観測できない (ロック競合は一時的な事象なので従来どおり stderr だけ)
- **注入を上限で切り詰めたら末尾に 1 行記す** (`(結果はここで切り詰めた: 上限 N バイト /
  <env 名>)`)。切るのは末尾・残すのは先頭なので、印が無いと親 Claude は「補助調査は
  ここで終わった」と読む
- 数え方は `$TMPDIR/explore-parallel/` の pid ファイルのうちプロセスが生きているもの
  (`os.kill(pid, 0)` のみ。`ps` は起動しない — pre の hook timeout は 5 秒で GC も
  同じ呼び出しで回るため)。zombie と権限の無いプロセスは「生きている」側に数える
  = 枠を余分に塞ぐ = 起動しない側に倒れる
- **数え上げから起動までを flock で直列化する** (`state.launch_gate()`)。PreToolUse
  hook 自体が同時に複数走るので、排他にしないと双方が「まだ枠がある」と読んで上限を
  超える。ロックを取れなかった回は起動しない (超えない側)。ロックファイルを作れない
  環境では直列化を諦めて進む (fail-open)
- **上限超過分はキューに積まない** (起動せず、通知と stderr の記録だけ)。遅れて届く
  補助調査には価値が無く、キューを持つと「いつ起動されるか分からない cursor」が増える
- 既定を 2 にしたのは、1 だと 2 本目以降の Explore に補助調査が一切付かず並走の価値が
  ほぼ消えるのに対し、2 なら主要な 2 本には付きつつ増え方を頭打ちにできるため
- どちらの変数も **0 以下・不正値は既定に倒す**。0 を「止める」にしないのは、それが
  `EXTERNAL_AI_EXPLORE_PARALLEL=0` と同義で、同じ意図に 2 つの綴りを作らないため
- **発火条件 (イベント / matcher) は変えていない**
- **`__main__.py` に `os.name != "posix"` ガードを入れた** (review 系 2 hook と同じ形)。
  直列化で `state.py` が `fcntl` を使うようになったため、無いと Windows では
  `import state` の ImportError で Agent ツール呼び出しのたびに hook error 通知が出る。
  停止処理は 0.10.0 から `os.killpg` + `ps` 前提なので、機能としては以前から POSIX 専用
- **CLI の検出はロックを取る前に済ませ、pre の予算を GC と共有する**。0.11.0 の検出は
  キャッシュが無い / 使えない環境で最大 3 秒の probe になったため、`launch_gate()` の
  内側に置くと GC (2 秒) + 検出 (3 秒) + ロック待ち (0.5 秒) で pre の hook timeout
  (5 秒) を超え、hook 自体が kill されて現在のアナライザを起動できない (0.10.0 で GC に
  ついて直したのと同型の失敗)。cold cache では先頭の 1 本が probe する間に他の pre が
  待ちきれず、上限に届かない副作用もあった。`__main__.PRE_BUDGET_SEC` (4 秒) の締切を
  GC の後に残った分だけ検出へ渡し、ロックが保持するのは数え上げと起動だけに戻した

テスト: `tests/test_concurrency_limit.py` (20 件) と `tests/test_posix_guard.py` (3 件)。
注入量は「5 本を並列に pre → 起動 2 本・注入 2 本分」と「逐次に 5 本 pre→post → 5 本分
積まれる」の両方を実測で固定した (掛け算の恒等式では上限が効いているかを判定できない)。
実装行を壊す mutation 10 通り (検出位置 / pre の予算 / 通知の有無と対象 / 切詰の向きと
マーカー / 上限と数え上げ) で先に落ちることを確認した。

### 3 hook 共通: cursor CLI の検出を `which(cursor)` 一本から改めた

0.10.0 までは `shutil.which("cursor")` だけで存在確認していた。`cursor` という名前は
環境によって指す実体が違う — Agent CLI 本体 (`cursor-agent`) / そこへ `exec` するシム /
**Cursor.app が入れる IDE ランチャー** (VS Code 系の `code` 相当) のどれでもありうる。
IDE ランチャーしか無い環境では `which` が当たるので、`cursor agent ...` を起動しては
失敗するまで待つ (review 系 hook では最大 600 秒) ことになる。

- **検出順は `cursor-agent` → `cursor`**。曖昧さの無い名前から先に見る。
  `cursor` を使う場合だけ `cursor agent ...` の形で起動する (`subcommand_for`)
- **汎用名 `agent` は候補にしない**。プロダクト名を持たないので、Cursor と無関係な実体
  (社内スクリプト・別ツールの別名) が PATH に居るだけで採用され、3 hook が渡す
  **リポジトリの差分や実装プランがそこへ届く** (起動 argv は `ps` からも見える)。
  候補を 1 つ増やすことは送信先を 1 つ増やすことなので、下振れに上限が無い側は取らない。
  `agent` に本体を置いている環境は `EXTERNAL_AI_CURSOR_COMMAND=agent` で明示指定する
  (probe も飛ぶので従来どおり動く)
- 候補は `--version` で応答するかを確認するが、**採用は候補順が決める**。失格でない
  最初の候補を使い、応答確認 (`PROBE_OK`) は「以降の候補を probe せずに確定できる」
  最適化としてのみ使う。応答の速さで順序をひっくり返すと、cold start の遅い本物
  (`cursor-agent`) が保留になった隙に後ろの `cursor` (IDE ランチャーでありうる) が
  勝ってしまい、この検出が解こうとしていた構成でそのまま失敗する。**応答を確認できない
  (timeout / 予算切れ) 候補は失格にしない** — 遅い本物を切ってレビュー機能が黙って
  止まるほうが、0.10.0 までの「掴んでから失敗を待つ」より悪い。明示的に失敗する候補
  (非 0 終了 / 出力なし) だけを失格にする
- **名前で同定できない候補 (`cursor`) は、`--version` の出力に `cursor` の語がある場合
  だけ「確認できた」とみなす**。無い場合も採用はする (挙動は 0.10.0 と同じ) が、
  キャッシュ TTL を短い側に置く
- 検出結果は `$TMPDIR/external-ai-assist/cursorcli.json` に TTL 付きでキャッシュする
  (**応答を確認できた場合 1 時間 / 見つからない場合と未確認のまま採用した場合 5 分**)。
  `is_available()` は編集ツールのたびに呼ばれるので毎回 probe しない。記録した実体の
  パスが `which` の結果と食い違ったとき、および**同じパスのまま inode / mtime が変わった
  とき** (別のツールを入れ直した・インストーラが置き換えた) は捨てて測り直す。
  ファイルは 0o600
- **共有 `$TMPDIR` に置かれたキャッシュを信用しない**。置き場 (hook が所有する 1 階層) は
  `flock.ensure_private_root` で所有者 / group·other 書込権 / symlink を検査し、
  さらに**記録された command が検出候補 (`CANDIDATES`) に無ければ捨てる**。
  `shutil.which` はセパレータを含む値をそのパスとして解決するため、この 2 つが無いと
  「他ユーザーが先回りしてキャッシュを置き、外部 AI CLI として起動する実体を選ぶ」
  経路ができる (state 系ディレクトリと同じ脅威モデル)
- probe の予算は 1 回 1.5 秒 / 合計 3 秒で、**呼び出し側から `deadline` でさらに縮め
  られる** (explore-parallel の pre は残骸 GC と同じ 5 秒の枠で回るので、GC が使った
  時間を引いた残りを渡す)。予算切れは保留 (`PROBE_UNKNOWN`) に落ちるだけなので、
  機能が黙って止まる方向には倒れない。応答しない probe の後始末は
  `kill_grace_sec` を 0.5 秒に縮めて行う (レビュー用 CLI 向けの既定 5 秒を probe に
  そのまま使うと、短い hook timeout を後始末だけで食い潰す)。
  `_common/subproc.run_captured` に `kill_grace_sec` を足した (既定は従来どおり)
- **キャッシュを使えない環境では hook 1 回ごとに検出が走る** (置き場の所有者 / 権限
  検査に落ちる場合。他ユーザー所有のディレクトリでは chmod での自己修復もできないため
  恒久的にこの状態)。予算内に収まるので機能は止まらないが、probe を完全に省きたい
  環境は `EXTERNAL_AI_CURSOR_COMMAND` で実体を固定する (README の「前提」節に記載)
- post-implementation-review の **pre-tool / post-tool は検出に 2 秒の締切を渡す**
  (`PER_TOOL_PROBE_BUDGET_SEC`)。この 2 フェーズは編集ツールのたびに走り、10 秒の hook
  timeout を git (最悪 7 秒) と分け合うため、検出の既定予算 3 秒をそのまま使うと合計が
  timeout と同着になる (ハーネスの kill が自前の fail-open より先に来る)。
  `tests/test_review_set.py::TestTimeoutBudgets` の突合に検出のぶんを足した。Stop
  (690 秒の枠) は締切なし
- **`EXTERNAL_AI_CURSOR_COMMAND`** (新規、3 hook 共通) に実体を設定すると検出と probe を
  飛ばす。検出が環境に合わないときの逃げ道で、指定した実体が見つからない場合は検出へ
  落ちず「cursor 無し」として扱う (利用者が指した実体と違うものを黙って使わない)
- explore-parallel の PID 再利用ガードの署名を `--trust --print --mode plan` (フラグ列
  のみ) に変えた。0.11.0 からは `cursor agent ...` と `cursor-agent ...` のどちらでも
  起動しうるため、環境で変わる argv[0] / サブコマンドを署名に含めない

**未実装 (実機確認が前提)**: IDE ランチャーと Agent CLI を**出力から確実に**見分けること、
および**未ログイン状態の検出**。`--version` はどちらの実体でも 0 で応答し、ログイン状態にも
依存しない (`cursor` の出力に `cursor` の語を求める判定は「確認できた / できない」の
区別に留め、採用の可否には使っていない)。`--help` の内容や失敗文言でのパターン判定は、
実機の出力を確認せずに入れると正常な応答を誤検出してレビュー機能を黙って止めうるので
採らなかった (検出順と候補の絞り込みで「両方が入っている環境で IDE ランチャーを掴む」
ケースは解消する)。このリリースでは実機 (cursor のログイン状態を含む) での確認は
行っていない。

テスト: `hooks/_common/tests/test_cursorcli.py` (検出順と候補順の優先 / 候補の絞り込みと
無関係な実体を起動しないこと / 曖昧な名前の同定と TTL の出し分け / キャッシュの無効化・
置き場の検査・候補名の制限・実体の入れ替わり / 予算と `deadline` / 固定指定 / argv 契約)。
実装行を壊す mutation 16 通り (候補の絞り込み / 同定検査 / 候補順 / 予算と `deadline` /
キャッシュの指紋と TTL / 固定指定 / サブコマンド) で先に落ちることを確認した。
**既知の空振りが 1 件**残っている: probe の kill 猶予 (`PROBE_KILL_GRACE_SEC`) を既定に
戻す mutation は、フィクスチャが TERM で死ぬか無視するかで経過時間が変わるため決定論的に
検出できない (TERM→KILL の段自体は `test_subproc.py` が押さえている)。
「予算が尽きたら probe しない」は経過時間ではなく**起動そのものの回数**で測る —
probe 記録の有無では「起動されたが kill が先に来た」形と区別が付かない。
3 hook のテストは `EXTERNAL_AI_CURSOR_COMMAND` で実体を偽 CLI に固定する
(固定しないと検出が開発機の本物の `cursor-agent` を掴んで `--version` を起動しうる)。

### 見送った変更: 同一ターン内 commit の差分復元 (床テストだけ追加)

pending に積んだ後 Stop までの間にそのパスを commit すると `git diff HEAD -- <path>` が
空になり、その変更はレビューされない (0.10.0 で「取得できませんでした」と通知する
ところまでは入っている)。「編集直後のディスク内容の指紋 (sha256) が Stop 時点の内容と
一致すれば、HEAD に入っているのは自分が書いた内容だ」と証明して復元する案を実装した
が、マージ前レビューで**内容を変えなかった編集**で破れることが分かったため取り消した。

HEAD 基準の diff が空になる最も多い原因は同一ターン内 commit ではなく「編集したが内容
が変わらなかった」(同じ内容の Write、revert して戻した編集) で、このとき指紋は当然
一致する。一方その状況で「そのパスを最後に変更した commit」はこのターンの成果ではなく、
その差分を復元すると**このセッションが一度も見ていない内容** (その commit が消した行)
まで外部 AI CLI へ送ることになる。**送信範囲が広がる側には倒さない**方針に従い、
0.11.0 では復元を出荷せず 0.10.0 の通知のみを維持する。

この失敗を固定する床テストだけ追加した
(`tests/test_stop_flow.py::TestSameTurnCommitNotification`
`::test_noop_edit_does_not_send_an_unrelated_historical_diff`。取り消した実装の上では
落ちることを確認済み)。復元するには「内容がこのセッションのものか」ではなく
**「その commit をこのターンに作ったか」**を示す必要がある (設計は未確定)。

## 0.10.0

**内部バックログの精査分 3 件 (explore-parallel の待機タイミング / 残骸の掃除、
exitplan-review の codex への受け渡し)。挙動変更を含むため minor bump。**

### explore-parallel: post を `async` hook にした (待ち時間の隠蔽が成立していなかった)

Agent ツールは **subagent が背景に移った時点で戻る**。公式 docs (`PreToolUse input` の
Agent 表) 逐語:

> `status` ... `"completed"` for foreground subagents, `"async_launched"` for background
> subagents. As of v2.1.198, subagents run in the background by default, so an omitted
> `run_in_background` also produces `"async_launched"`
>
> For background subagents, the tool returns when the task moves to the background

つまり `PostToolUse(Agent)` は Explore の完了時ではなく**起動直後**に発火する。0.9.1 まで
の post は同期 hook のまま最大 `TIMEOUT_SEC` (60) 秒ポーリングしていたので、「並走して
待ち時間を隠す」という設計と裏腹に、Explore が走り出した直後に親を 60 秒止めていた。

`hooks.json` で post を `"async": true` にして解消した (docs `Run hooks in the background`:
"set `\"async\": true` to run the hook in the background while Claude continues working"、
"After the background process exits, Claude Code delivers the `additionalContext` and
`systemMessage` fields from the hook's JSON response to Claude on the next conversation
turn")。**発火条件 (イベント / matcher) は変えていない** — 変わるのは「親をブロックするか」
と「結果が届くのが次ターンになるか」の 2 点だけ。

- `tool_response.status` を読んで待機を出し分ける案は採らなかった。async 化すると
  foreground / background のどちらでも親は止まらないので、分岐しても挙動が変わらない
- `timeout` は async 化後は強制されない (docs 逐語)。`hooks.json` の `90` は意図の記録として
  残し、待機の実上限は `cursor.TIMEOUT_SEC` 側に持つ
- **実発火 (次ターンに `additionalContext` が本当に届くか) はハーネスでしか確認できない**。
  本リリースでは `tests/test_hook_registration.py` で登録形 (post は async / pre は同期 /
  発火条件は据置) を契約として固定するに留めている

### explore-parallel: 孤児 analyzer の停止と残骸の TTL GC

`post()` の後始末に到達しない経路がある — Agent ツールの失敗、ユーザー中断、セッション
終了、`async` hook が `claude -p` の teardown で kill される場合 (docs: outcome
`cancelled`)。0.9.1 まではこれらで `$TMPDIR/explore-parallel/` の pid / 結果ファイルが
無期限に残り、バックグラウンドの Cursor Agent も自然完了まで走り続けていた (課金)。

- `state.stale_entries()` が `ORPHAN_TTL_SEC` (900 秒) 超の残骸を拾い、
  `__main__.gc_orphans()` が **pre / post の両方**で掃除する。経過時間は **pid ファイルの
  mtime (= 起動時刻)** で測る — 結果ファイルの mtime は analyzer が書くたびに更新されるので、
  それを基準にすると「走り続けている孤児ほど新しく見えて残る」逆転が起きる
- 現在の `tool_use_id` は除外し、`GC_BUDGET_SEC` (2.0 秒) で打ち切る (pre の hook timeout
  5 秒を壊さない)。取りこぼしは次回の GC が拾う
- **停止は process group ごと** (`os.killpg`、SIGTERM → 猶予 → SIGKILL)。`pre` は
  `start_new_session=True` で起動している (pgid == pid) のに、0.9.1 までは
  `os.kill(pid, SIGTERM)` で**グループリーダーだけ**を止めており、cursor-agent (node) の
  孫プロセスが取り残されていた
- signal を送る前に `ps -ww -o command=` の cmdline を起動 argv の署名と突合する
  (pid ファイルは TTL 超過まで残るため、その間に pid が別プロセスへ再利用されうる)。
  **判定できないときは送らない側に倒す**。実行ファイル名は照合しない — `cursor` は実体へ
  `exec` するシムのことがあり、名前まで要求すると「シム環境では一切 kill できない」=
  ガードではなく停止処理の無効化になる
- **マージ前レビューの指摘**: 署名 (`agent --trust --print --mode plan`) だけでは足りない。
  同じ argv で cursor を起動する hook が本 plugin 内に他にもあり (exitplan-review /
  post-implementation-review)、TTL 超過まで残った pid ファイルの pid がそれらに再利用
  されていると署名照合を素通りして無関係なレビューを `killpg` で撃つ。`ps -o etime=`
  (POSIX。`etimes` は procps 拡張で macOS に無く、`lstart` は locale 依存) で
  **プロセスの開始時刻**も取り、pid ファイルの mtime (= 起動時刻) 以前であることを要求する
  ように直した。`pre` は Popen 直後に pid ファイルを書くので自分の analyzer なら必ず
  満たす。`ps` が取れない・解析できない・mtime が取れない場合はいずれも送らない側
- **マージ前レビューの指摘**: 停止を確認できなかった孤児まで無条件に掃除していた。
  同一性の確認や signal が失敗する経路 (`ps` が一時的に使えない・cmdline が切り詰められた
  ・signal が例外を投げた) では `reap_orphan()` が停止できずに戻るが、その直後の掃除が
  **その孤児を追える唯一の記録である pid ファイル**を消してしまい、以後どの GC も再試行
  できなくなる (ハングした Cursor が走り続けて課金され続ける)。`reap_orphan()` に停止の
  確度を返させ (`state.REAP_STOPPED` / `REAP_SIGNALED` / `REAP_UNCONFIRMED`)、
  **走っていないことを確認できたか、停止 signal の送出を実際に試みたときだけ**掃除する
  ように直した。未確定 (および `reap_orphan()` 自体が例外で落ちた場合) は pid / 結果
  ファイルを残して次回の GC に委ねる — 結果ファイルも残すのは、孤児がまだ書いている最中で
  ありうるうえ、pid だけ残しても対になる出力が失われるため。analyzer が登録から外れた名前 /
  pid ファイルの無い結果だけの残骸は、そもそも止める対象を追えないので従来どおり掃除する
- **マージ前レビューの指摘**: その掃除の契約が `post()` 側に反映されていなかった。timeout
  時に analyzer がまだ走っていて `terminate()` が False を返す経路 (同一性を確認できない /
  signal を送出できない) でも無条件に pid ファイルを消し、続けて結果ファイルも消していた。
  GC が拾える唯一の記録を post が消すと、走り続ける Cursor をもう誰も追えない。
  **未確定なら post も両ファイルを残す**ように揃えた (結果の読み取り自体は best-effort で
  続ける — 掃除しないだけで、その後にファイルを見るのは中身を読まない GC だけなので
  二重注入にはならない)
- **マージ前レビューの指摘**: リーダーが死んでいるだけで「停止済み」と報告していた。
  `pre` が作った独立 process group には、cursor 本体 (グループリーダー) が exit / crash
  した後も孫が残って走り続けることがある。リーダーだけを見て `REAP_STOPPED` を返すと、
  GC が pid 記録を消した時点で group を撃つ機会が永久に失われる。リーダーが居ないときは
  **group の生存メンバー**を見るようにした。リーダーの cmdline はもう読めないので、
  同一性は「生きた (非 zombie) メンバーが居ること」(pgid の番号はメンバーが残っている
  限り再割当てされない) と「メンバーの開始時刻がいずれも pid ファイルの mtime より前で
  ないこと」(メンバーは analyzer の子孫なので起動時刻以降に生まれる) の 2 つで見る。
  `ps -A -o pid=,pgid=,stat=,etime=` を 1 回呼んでメンバー単位で判定し、判定不能は
  すべて未確定側。**限界**は「group が一度空になってから pgid の番号が再利用され、その
  新しいリーダーも既に死んでいる」という二重の偶然を弾けないこと (CLAUDE.md に明記)
- **マージ前レビューの指摘**: その group 側の判定を `post()` が通っていなかった。post は
  リーダーの生死しか見ておらず、リーダーが post の完了前に exit / crash して独立 process
  group に孫が残った場合、停止を試みないまま掃除に進んでいた。**その group を追える唯一の
  記録 (pid = pgid) がそこで消える**ので、上で入れた leaderless-group GC も以後その孫に
  手が届かない (走り続けて課金される)。post も cleanup の前に `_reap_leaderless_group` を
  通し、生存メンバーが居れば停止を試み、未確定なら pid / 結果ファイルを対で残すようにした。
  あわせて pid が正でないときは group 判定に入らないようにしている
  (`killpg(0, sig)` は**呼び出し側自身の process group** = hook プロセスを撃つため)
- **マージ前レビューの指摘**: 生存判定 (`os.kill(pid, 0)`) が zombie を「走行中」と読んで
  いた。**PID 1 が孤児を reap しないコンテナ**では、処理を終えたリーダーが zombie として
  group に残り `os.kill(pid, 0)` が成功し続ける。停止経路 (`terminate()`) に進んでも
  zombie の `ps -o command=` は `<defunct>` しか返さず署名を照合できないため、**毎回
  `REAP_UNCONFIRMED` に倒れて pid / 結果ファイルが永遠に残る** (孤児は既に居ないのに GC が
  収束しない。group に孫が残っていてもそれが撃たれない)。production 側の生存判定でも
  `_common/subproc.pid_is_zombie()` を使い (0.10.0 でテストヘルパー `_alive` だけ対応済み
  だった)、**zombie は停止済み**として group 側の判定に進めるようにした。判定不能な環境
  (`/proc` も `ps` も使えない) では従来どおり `os.kill` の結果に従う
- **マージ前レビューの指摘**: `os.killpg` の失敗を握りつぶしたまま「停止を試みた」と
  報告していた。`PermissionError` / その他の `OSError` では停止 signal が届いていない
  のに `terminate()` が無条件に True を返すため、**TERM も KILL も送れていないのに
  `REAP_SIGNALED` として pid 記録が消えていた**。`_signal_group()` に送出可否を返させ、
  TERM / KILL の**どちらも送出できなければ False** (= 未確定) にした。
  `ProcessLookupError` (group にメンバーが居ない) は「止めるものが無い」= 目的達成なので
  True 側、TERM が通って KILL だけ失敗した場合も True (停止 signal は届いており、group が
  残っていれば次回の GC が同じ手順で再試行できる)。**ただしこの「TERM が通れば True」は
  group が生き残る穴を残していた** — 次項で判定そのものを差し替えている
- **マージ前レビューの指摘**: その `_signal_group()` 化のあとも、**TERM の送出成功が
  KILL の失敗と OR で残って**いた。group が SIGTERM を無視し、続く SIGKILL が
  `PermissionError` 等の `OSError` で送出できなかった経路では、group が生きているのに
  `_stop_group()` が True (= `REAP_SIGNALED`) を返し、やはり pid 記録が消えていた。
  判定を「signal を送れたか」ではなく **「猶予後に group が止まったか、または SIGKILL まで
  送出できたか」**に変えた。エスカレーションに失敗して group が残っていれば False =
  停止未確定で、記録を残して次回の GC が同じ手順で再試行する
- **マージ前レビューの指摘**: GC の予算 (`GC_BUDGET_SEC` 2 秒) をエントリ**間**でしか
  見ていなかった。1 件の `reap_orphan()` は `/proc` の無い環境 (macOS 等) で `ps` を複数回
  (各 2 秒 timeout) 呼び、さらに TERM の猶予 (2 秒) を待つため、**1 件だけで `hooks.json` の
  同期 PreToolUse timeout (5 秒) を超えて hook 自体が kill され**うる。そうなると現在の
  analyzer を起動できないうえ、記録は残るので次回もまた同じ孤児から処理して同じところで
  死ぬ (同じ残骸に毎回当たり続ける)。残り予算 (deadline) を `reap_orphan()` →
  `terminate()` / `_reap_leaderless_group()` → `_stop_group()` まで持ち回り、**`ps` の
  timeout と TERM の猶予を残り予算で cap** するようにした (`_common/subproc` の生死・
  同一性判定にも `timeout_sec` を足してある)。予算が尽きたら `REAP_UNCONFIRMED` で戻して
  記録を残す — 判定不能側 = 掃除しない側に倒れるので、**予算超過で hook が死ぬ方向には
  決して倒れない**。`post()` は `async` hook で harness の timeout が掛からないため、
  従来どおり予算なしで回す
- `PostToolUseFailure(Agent)` を `hooks.json` に足して即時掃除する案は**採っていない**。
  イベント自体は実在するが、新しいイベントの登録は「どの hook がどの条件で発火するか」の
  変更にあたる。TTL GC が同じ失敗モードを発火条件を変えずに覆う

停止処理が POSIX 依存 (`os.killpg` / `ps`) になったため、README の Windows 非対応の記述を
更新した (Windows では同一性を確認できず、停止をあきらめる側に倒れる)。

### exitplan-review: codex への受け渡しを stdin 一本化

0.9.1 まではプロンプトを引数、プラン本文を stdin に分けており、`codex` の「引数のプロンプト
と piped stdin を併用すると stdin が block として追記される」挙動に依存していた。この併用
挙動が無い版では **stdin が無視されてプラン本文抜きでレビューが走る** — 結果は当然 clean に
ならないので、利用者から見ると「プランを見ていないレビューで差し戻された」ことになる。
しかも失敗が静かなので気付けない。

テンプレートとプランを連結して `codex exec -s read-only --ephemeral -` に一本化し、版依存を
外した。`-` を解さない版では引数が足りず非 0 終了 → `subproc.run_for_output` が None →
**fail-open** (レビューなしで通す) に倒れる。レビュアーの失敗は fail-open という既存の契約と
同じ側で、静かな誤差し戻しより軽い。長いプランを argv に載せなくなるので引数長の上限に
当たるリスクも消える。

あわせてプロンプト 3 本 (`planning-codex.md` / `planning-cursor.md` /
`post-implementation-cursor.md`) の「`<stdin>` に記載された…」を実際の渡し方に合わせて
「末尾の『## レビュー対象…』節にある…」へ直した。codex 側は今回の変更に伴う追随だが、
**cursor 側 2 本は元から誤記**だった — cursor には最初からプロンプト末尾に埋め込んで
argv で渡しており、stdin は使っていない。同じ 1 文が 3 ファイルに複製されていたので
まとめて直している。

**README に「検証済み codex バージョン」は書いていない**。本リリースでは codex を実際に
起動していないため、実測していない版数を書けない。

### 対応不要と判断した項目

- **exitplan-review の `decision: "block"` → `permissionDecision: "deny"` 移行**: 記載の
  欠陥は既に存在しない。0.8.0 で `hookSpecificOutput.permissionDecision` へ移行済みで、
  公式 docs の現行仕様 (「PreToolUse previously used top-level `decision` and `reason`
  fields, but these are deprecated for this event」) と一致していることを逐語で再確認した
- **`cursor` の存在確認 (`which(cursor)`) が IDE ランチャーや未ログインを誤検出する件**:
  未着手。再現に実機の PATH 事情 (シムと IDE ランチャーの衝突) と `cursor-agent --version`
  の応答が必要で、外部 AI CLI を起動しない本リリースの制約下では再現も回帰テストも
  書けない。検出順 (`cursor-agent` → `agent` → `cursor`) と TTL キャッシュの設計も
  実測なしには選べないため、実測できる場で扱う

追加した各テストは、対応する実装行を意図的に壊した状態 (mutation) で先に落ちることを
確認してから採用した (10 パターン)。うち 2 件は当初 mutation を素通りしていた —
犠牲プロセスが test プロセスの直接の子で、SIGTERM を受けても zombie として残り
`os.kill(pid, 0)` が成功し続けるため。`Popen.poll()` で reap して判定するよう直した。

**マージ前レビューの指摘**: 同じ zombie の罠が `tests/test_orphan_gc.py` の生死判定ヘルパー
(`_alive`) 側にも残っていた。PID 1 が孤児を reap しないコンテナでは、kill に成功した孫が
zombie として残って `os.kill(pid, 0)` が成功し続けるため、group 停止が正しく効いているのに
ヘルパーが「生存」と報告し、group 停止のテスト 4 件が待ち時間ののちに落ちる。`_common` の
timeout テストが同じ理由で使っている `subproc.pid_is_zombie()` で zombie を除外するよう
直した (判定不能な環境では従来どおり `os.kill` の結果に従う)。zombie を人工的に作って
ヘルパーの契約を固定するテストを添えてある。

上記 3 件 (post の掃除 / リーダー亡き group / signal の送出可否) の回帰テストは、修正前の
`cursor.py` を使い捨てコピーに展開した状態で**先に落ちること**を確認してから採用した
(`TestPostRetention` 1 件・`TestLeaderlessGroup` 4 件・`TestSignalDelivery` 3 件が失敗、
うち「孤児の孫プロセスが残っている」「TERM も KILL も送出できていないのに送ったと報告して
いる」は挙動そのものの失敗)。同じクラスの残り 2 件は修正前でも通る**正常経路側の対照**
(停止できたら従来どおり掃除する / group ごと消えていれば停止扱い) で、修正が常時発動して
いないことを示す。

続く 2 件 (post の group 判定 / zombie のリーダー) の回帰テストも同じ手順で、修正前の
`cursor.py` を使い捨てコピーに展開した状態で**先に落ちること**を確認してから採用した
(`TestPostLeaderlessGroup` 2 件・`TestZombieLeader` 2 件がいずれも失敗)。失敗の内訳は
「post がリーダー亡き後の group を撃たず、孫が走り続けている」「停止を確認できていないのに
pid 記録を消している」と、zombie のリーダーに対して `REAP_SIGNALED` / `REAP_STOPPED` を
返すべき場面で `REAP_UNCONFIRMED` が返ること 2 件。

## 0.9.1

**内部バックログの「テストが無い」指摘への対応 (テスト追加が中心。ただしマージ前
レビューで見つかった 1 件は実装のバグ修正を伴う。patch bump)。**

調査の結果、exitplan-review / explore-parallel とも既存の `tests/` (それぞれ 81 件・
8 件) が指摘項目の大半を既にカバーしていることが判明した。残っていた具体的な gap
のみを追加する:

- exitplan-review: `release_slot` が別プランに `last` を追い越された後も
  そちらを巻き込んでクリアしないこと、`build_reason` が完了順ではなく
  `REVIEWERS` の固定順 (cursor→codex) でセクションを組み立てること、
  同一プランへの `reserve_slot` を 5 スレッドで並行呼び出ししても勝者が
  1 件だけであること (`_common.flock` の排他が効いていることの直接検証) を追加
- explore-parallel: `tool_use_id` / `prompt` が空のときの no-op、アナライザが
  `is_available()=False` のときの no-op、待機が timeout したときの
  SIGTERM + 出力なし、8000 バイト超の出力切詰、pid ファイルが欠落していても
  結果ファイルがあれば返す fallback、をそれぞれ追加

追加した各テストは、対応する実装行を意図的に壊した状態 (mutation) で先に
落ちることを確認してから採用した。

**マージ前レビューの指摘 (追加修正)**: explore-parallel の post フェーズは
`is_available()` が False (CLI が PATH から消えた等) だと `analyzer.post()` 自体を
呼ばずに skip していた。pre で既に analyzer を起動済みの場合、この skip は pid
ファイルと稼働中プロセスを孤児にしてしまう (`__main__.py` の「post は起動済み
analyzer を必ず reap する」という不変条件に違反していた)。`is_available()` は
pre (起動可否) のゲートに限定し、post では常に `analyzer.post()` を呼んで reap
するよう修正した。`tests/test_early_returns.py` を「pre 成功 (偽 cursor あり) →
cursor が PATH から消える → post」という遷移で検証するよう書き換え、pid / 結果
ファイルが残らないことを確認する。

**別途判明した設計上の欠落 (本 batch では未対応)**: explore-parallel には
exitplan-review / post-implementation-review が持つような周期的な孤立ファイル
GC が無い (`post()` 正常完了時の後始末のみ)。内部バックログの記載は GC の
存在を前提にテストを求めていたが、実装自体が無いため今回はテスト対象から
外した。GC の要否・TTL 設計は別課題として扱う。

## 0.9.0

**2026-08 内部バックログ精査の第 2 弾 (誤 block / 外部送信制御 / 長時間 block の
離脱率低減)。挙動変更を含むため minor bump。**

### 1. post-implementation-review: 同一ターン内で commit した変更が黙って消えるのを解消

`state.py` は pending 記録時に git を呼ばない設計 (PostToolUse を軽く保つため) の
ため、変更を pending に積んでから Stop までの間にそのパスを commit すると
`git diff HEAD -- <path>` が空になり、0.8.0 以前は一度もレビューされないまま
黙って消費されていた。

基点を「pending 記録時点の HEAD」にずらして遡って diff を復元する案は採らない:
`git diff <base> -- <path>` は base 以降にそのパスを通過した**全ての変更**を
拾ってしまう。他人の commit が pull で入っただけでも成立し、この plugin が
差分を送る外部 AI CLI への送信範囲が広がる。同種の懸念に対し、`git rev-list
--not --remotes` で「その範囲の commit がどのリモートにも存在しない」ことを
証明できた場合だけ復元する案も検証したが、この証明は「リモート由来でない」
ことしか示せず「このセッションが書いた」ことは示せない。同一 worktree を
共有する別のローカルの書き手 (別セッション・人間の手動 commit) が push せずに
同じパスへ commit した内容まで復元して送ってしまうことが判明したため、
この案も採用しない。

- HEAD 基準の diff が空になった tracked パスは**復元を試みない**。空になった
  理由 (同一ターン内 commit・別の書き手の commit・pull/merge・単に無変更) は
  区別せず、常に同じ扱いにする
- パスを黙って消費せず、そのパスが実在するなら `systemMessage` に
  「差分が空で取得できませんでした (commit 済みの可能性)」として列挙し、次ターン
  以降に繰り返し報告しないよう pending からは外す
- 安全な復元には編集時点の内容退避 (PostToolUse の時点でファイル内容を保存し、
  Stop 時に比較する) が要るが、「PostToolUse を軽く保つ」という既存の設計と
  衝突するため見送る。**送信範囲が広がる方向には倒さない**方針を優先する
- 詳細な設計判断の変遷は `hooks/post-implementation-review/CLAUDE.md` の
  「HEAD 基準が空になったパスは復元せず通知する」節、および「却下した設計案」
  節を参照

### 2. Windows で `fcntl` の import 失敗により毎ツール呼出で hook error 通知が出る問題を修正

`_common/flock.py` (排他ロック) と `post-implementation-review/state.py` は
`fcntl` を直接 import しており、Windows には存在しないモジュールのため、
`exitplan-review` と `post-implementation-review` は起動直後の import 例外で
毎ツール呼出のたびに hook error 通知が出ていた (README の「前提」節には以前から
この制限を明記していたが、実際にクラッシュを防ぐ判定は無かった)。

- 両 hook の `__main__.py` 冒頭に `os.name != "posix"` の判定を追加し、`fcntl` に
  依存する他モジュールを import する前に exit 0 で抜けるようにした
- `explore-parallel` はこの 2 つに依存しない実装のため対象外 (Windows での動作は
  引き続き未検証)

### 3. cursor/codex を hook プロセスの cwd ではなくリポジトリ root で起動するよう修正

`post-implementation-review/cursor.py` と `exitplan-review/{cursor,codex}.py` は
起動 cwd を指定しておらず、外部 CLI は hook プロセス自身の cwd (Claude Code の
起動ディレクトリ) で起動されていた。Claude Code をリポジトリのサブディレクトリで
起動したセッションでは、差分のパス (`gitscan.py` が返す worktree root 相対) と
cursor/codex のワークスペースが食い違い、参照・探索が外れる。

- `post-implementation-review`: `cursor.review()` に `cwd` キーワード引数を追加し、
  `_run_review` が解決済みの worktree root を渡す
- `exitplan-review`: 新設した `_common/gitroot.py` (`worktree_root`。
  `post-implementation-review/gitscan.py` の同名関数はここへ委譲するよう統合) で
  payload の cwd から root を解決し、`cursor.review()` / `codex.review()` に渡す
- git 外 (`worktree_root` が None) の場合は `cwd=None` のままとし、レビュアー自身の
  既定 (hook プロセスの cwd) に委ねる (挙動不変)

### 4. 共有 `$TMPDIR` で state / レビュー結果ファイルが他ユーザーから読める問題を修正

state ファイル・Bash スナップショット・レビュー結果の参照コピーは絶対パス一覧や
レビュー本文 (コード抜粋) を含むが、既定 umask のまま作成されていたため、
macOS の `$TMPDIR` はユーザー専用ディレクトリで実害が無い一方、Linux の共有
`/tmp` では他ユーザーから読めた (`-rw-r--r--` を実機で確認)。

- `_common/flock.py`: 新規作成するディレクトリを 0o700、ファイルを 0o600 で
  作るよう変更 (`locked_file` / 新設 `write_private`)。`os.makedirs(mode=...)` が
  最後の階層にしか mode を適用しない仕様のため、多階層パスの中間ディレクトリも
  1 階層ずつ 0o700 で作る `_makedirs_private` を追加
- 旧版が既定 umask で作った**既存**ディレクトリは、`stategc.gc_stale()`
  (post-implementation-review、Stop 契機) と `_gc_stale_markers()`
  (exitplan-review、ExitPlanMode 契機) から新設 `flock.harden_dir` を呼び、
  periodic GC のたびに 0o700 へ締め直す (retrofit)。共有 `/tmp` で他ユーザー
  所有のディレクトリを掴んだ場合の chmod 失敗は fail-open で無視する
- 既存ファイルの権限までは retrofit しない (親ディレクトリが 0o700 になれば
  他ユーザーは traversal 自体ができず、ファイル単体の mode に関わらず読めなく
  なるため)

### 5. 事前に作られた状態ディレクトリを無条件に信用していた問題を修正 (マージ前レビューの指摘)

共有 `$TMPDIR` では、hook がまだ一度も動いていない環境で他ユーザーが先回りして
状態ディレクトリ (`state_root()` / exitplan-review の `marker_dir`) を作れる。
`_makedirs_private` は「既に存在する」だけで受け入れて早期 return しており、
後段の `harden_dir` による締め直しが所有者違いで失敗してもその失敗を無視して
いた。結果、攻撃者が所有する誰でも書けるディレクトリを作られると、配下の
0o600 ファイルをディレクトリの書込権限で列挙・削除・差し替えでき、この plugin
がファイル単体を 0o600 にした意味が失われていた。

- `_common/flock.py`: hook が所有する最上位ディレクトリ (1 階層) だけを対象に
  検査する `ensure_private_root` を新設。新規作成なら無条件に安全、既存なら
  所有者 (実効ユーザー一致) と権限 (group/other 書込不可) を検査し、
  **どちらも満たさなければ、その場で締め直しが成功したかに関わらずこの回は
  使用を拒否する** (`UnsafeStateDirError`)。「見つかった時点で緩かった」という
  事実自体が、緩かった間に他ユーザーが中身を書き換えた可能性を否定できない
  ため。締め直し自体は次回以降のために試みるので、自己所有で chmod が効く
  環境なら 1 回のスキップだけで自己修復する。symlink には chmod を呼ばない
  (symlink を状態ディレクトリとして掴まされた場合、既定で symlink を辿る
  `os.chmod` を無条件に呼ぶと symlink 先の権限を変えてしまうため)
- **`_makedirs_private` 自体は変更しない**: この再帰は必ず `$TMPDIR` 自身
  (典型的には root 所有・group/other 書込可な sticky-bit 共有ディレクトリ) まで
  遡るため、既存ディレクトリの検査をここに混ぜると `$TMPDIR` 自体を弾いて
  hook の初回起動が壊れる。検査は hook が所有するちょうど 1 階層に絞った
  `ensure_private_root` の責務にした
- post-implementation-review: `handle_pre_tool` / `handle_post_tool` /
  `handle_stop` それぞれで、`review_enabled()` / `cursor.is_available()`
  (`handle_pre_tool` はさらに `bash_tracking_enabled()`) の**後**・
  `stategc.gc_stale()` (`handle_stop` のみ) の**前**に呼ぶ。前者より前に
  置くと、機能を使っていない利用者にまで毎ツール呼び出し/毎ターン無関係な
  `os.mkdir`/`chmod` の試行や通知が発生してしまう (マージ前レビューの指摘)。この結果
  `handle_stop` は **`stategc.gc_stale()` を無効化中 / cursor 未インストール中は
  呼ばなくなった** (以前は先頭で無条件に呼んでいた) — 無効化中に GC が
  止まるのは pre-tool/post-tool が既にその間 state を一切書かないのと整合的
  だが、無効化前に溜まった残骸は再度有効化するまで掃除されない副作用がある。
  `pre-tool` / `post-tool` は安全でなければ state を書き込まず log のみ
  (ツール呼び出しごとにエラーに見える通知は出さない)。`handle_stop` は
  利用者向けに `systemMessage` で 1 行 (「状態ディレクトリ...の所有者/権限が
  信頼できないため、このターンはレビューをスキップしました」) 通知する
- exitplan-review: `main()` で `active` (レビュアー選択が空でない) の判定の
  **後**・`_gc_stale_markers()` の**前**に `marker_dir` を検査する。post-implementation-review
  と同じ理由 (機能を使っていない利用者への無関係な通知を防ぐ) で、この結果
  `_gc_stale_markers()` は以前より**大きく後ろ**にずれた: `tool_name ==
  "ExitPlanMode"` の判定直後という無条件の位置から、`session_id` 存在・
  `tool_input` が dict・`plan` が非空文字列・`review_enabled()` /
  `EXTERNAL_AI_REVIEW_MAX<=0` の無効化判定・`selected_reviewers()` の
  `active` 非空、の**全てを通過した後**でしか呼ばれなくなった。つまり
  plan が空・`tool_input` が不正といった早期 exit でも GC が走らなくなる
  (post-implementation-review 側は enable/cursor の 2 判定だけ後ろにずれた
  のに対し、exitplan-review は判定が多い分ずれ幅も大きい)。拒否されたら
  それまでに溜まった notices (未知のレビュアー名の警告等) と合わせて 1 行
  通知してレビューを行わない
- テスト: `_common/tests/test_flock.py::TestEnsurePrivateRoot` (新規作成・
  自己所有での retrofit・所有者違い・symlink・通常ファイルの衝突を単体で検証)、
  `post-implementation-review/tests/test_stop_flow.py::TestUnsafeStateDir`、
  `exitplan-review/tests/test_unsafe_marker_dir.py` (いずれも
  world-writable ディレクトリを人工的に作って拒否を確認する end-to-end)

### 6. 追跡ファイルの削除が同一ターン内で commit されると通知からも漏れていた問題を修正 (マージ前レビューの指摘)

上記 1. の「HEAD 基準の diff が空のパスは復元せず通知する」対応は、そのパスが
**ディスク上に実在する**ことも通知の条件にしていた。追跡ファイルの削除が
同一ターン内で commit されると、HEAD 基準の diff が空になるだけでなく削除に
よってディスク上からもパスが消えるため、この条件だけ満たせず、通知対象からも
pending からも漏れて黙って claim が完了していた (commit 済みの変更が一度も
レビューされないまま消える、という 1. が解消したはずのバグを削除のケースだけ
再現していた)。

- `post-implementation-review/__main__.py::_collect_diffs`: `batch.unretrievable`
  への追加条件からディスク上の実在チェックを外した。追跡 (untracked ではない)・
  HEAD が存在する・HEAD 基準の diff が空、の 3 条件のみで通知対象にする
- 一度も commit されていないファイル (作成後、同一ターン内で削除して一度も
  commit しなかった一時ファイル等) との区別は諦めた: どちらも「HEAD 上に
  存在しない」状態になった時点で `git cat-file -e HEAD:<path>` が両方とも
  失敗し、この hook の git 予算に収まる cheap な状態確認だけでは区別できない
  (履歴全体を辿れば区別できるが、予算超過になる)。雑音低減より正当な削除を
  落とさないことを優先し、区別を諦めて常に通知する
- テスト: `tests/test_stop_flow.py::TestSameTurnCommitNotification::
  test_committed_deletion_is_reported_not_silently_dropped`

## 0.8.0

**Stop / PreToolUse(ExitPlanMode) の hook 出力形式を見直した batch (2026-08 内部
バックログ精査)。挙動 (Claude が指摘を読んで継続する) は変えず表示形式のみ変更する
ので minor bump。**(4. で post-implementation-review の既定表示形式が Claude Code の
実行版数に応じた自動選択に発展したが、「Claude が指摘を読んで継続する」という効果は
どちらの表示形式でも変わらないという前提は一貫している)

### 1. post-implementation-review: Stop の既定を `decision: "block"` から `hookSpecificOutput.additionalContext` に変更

0.7.0 までは指摘があるたび `decision: "block"` を返しており、Claude Code のトランス
クリプト上で毎回**エラー扱い**として表示されていた。正常に完了したレビューがエラー
通知に見えるのは離脱率の観点で好ましくない。公式 Hooks reference
(`Stop decision control` 節) 逐語:

> `hookSpecificOutput.additionalContext`: Non-error feedback for Claude. The
> conversation continues so Claude can act on it, but unlike `decision: "block"` it
> is shown in the transcript as hook feedback rather than a hook error.
>
> It keeps the conversation going through the same loop protections as
> `decision: "block"`, namely the `stop_hook_active` input and the
> 8-consecutive-continuation cap, but the transcript labels it "Stop hook feedback"
> and no hook error notification is shown.

- **既定を `hookSpecificOutput.additionalContext` (`hookEventName: "Stop"`) に変更**。
  ループ保護 (`stop_hook_active` / 8 連続上限) はハーネス側の同一機構なので Claude の
  動作は変わらず、表示だけが変わる
- **実機確認 (nested `claude -p`, CLI 2.1.251, 2026-08-30)**: `additionalContext` を
  返した次の Stop payload が `stop_hook_active: true` で再度発火することを確認した
  (継続が実際に起きている)。確認は 2 段階で行った: 1 段目は injection 文言で試し、
  Claude が「フック出力経由の注入」と見なして拒否したため、これだけでは指摘への
  関与の証拠にならなかった。2 段目で `build_reason()` と同じ形の現実的な指摘文に
  差し替えたところ、Claude は指摘を 1 件ずつ評価し理由を添えて明示的にスキップする
  応答をした (`decision: "block"` の `reason` と同様に指摘へ関与することを確認済み)
- **公式 changelog 記載の対応下限は CLI 2.1.163 (2026-06-04)**: 「Hooks: Stop and
  SubagentStop hooks can now return `hookSpecificOutput.additionalContext` to give
  Claude feedback and keep the turn going without being labeled a hook error」
  (逐語)。これ未満の CLI では効かない可能性がある
- **新設 `EXTERNAL_AI_POST_REVIEW_MODE`** (既定 `context`)。`block` にすると 0.7.0
  までの `decision: "block"` に戻せる (2.1.163 未満の CLI を使っている場合や、外部
  ツールが hook のエラー扱いをシグナルとして監視している場合の避難路)

### 2. exitplan-review: 既定 block 経路を deprecated な top-level `decision`/`reason` から移行

0.6.0 の CHANGELOG に「既知の未対応」として記載し「移行は core の差し戻し経路を
触るので、実機検証を伴う独立の変更として扱うべき」として見送っていた移行を実施した。
公式 Hooks reference (`PreToolUse decision control` 節) 逐語:

> PreToolUse previously used top-level `decision` and `reason` fields, but these are
> deprecated for this event. Use `hookSpecificOutput.permissionDecision` and
> `hookSpecificOutput.permissionDecisionReason` instead. The deprecated values
> `"approve"` and `"block"` map to `"allow"` and `"deny"` respectively. Other events
> like PostToolUse and Stop continue to use top-level `decision` and `reason` as
> their current format.

- **`MODE=block` (既定) の出力を `{"decision": "block", "reason": ...}` から
  `{"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
  "permissionDecisionReason": ...}}` に変更**。`"deny"` の `permissionDecisionReason`
  は Claude に見える (docs: "For `"deny"`, shown to Claude") ので、指摘を読んで再度
  `ExitPlanMode` を呼ぶという既存の挙動は変わらない
- **`MODE=context` はこの移行と無関係**。`permissionDecision` を意図的に省く設計
  (`"defer"` は `additionalContext` を無視し、省略形は docs に明示が無いため)
  は変えていない
- **PostToolUse / Stop の top-level `decision` / `reason` は現行フォーマットのまま**
  (docs 逐語: "Other events like PostToolUse and Stop continue to use top-level
  `decision` and `reason` as their current format")。1. の post-implementation-review
  側の変更は deprecation 対応ではなく別の理由 (hook error に見せない) による
- **移行前に 0.7.0 までの block 動作を固定してから envelope だけ置き換えた**。
  `tests/_testutil.py::assertBlocked` を新形式の検証に更新し、`permissionDecisionReason`
  を `data["reason"]` としてエイリアス返却することで、reason の本文・reviewer 別
  ヘッダ・マーカー状態遷移を検証する既存テスト群を書き換えずに済ませた

### 3. README を実装に合わせて修正 (内部バックログの精査で判明した乖離)

- `plan_hash` の説明を「先頭 2000 文字の正規化版」から「プラン全文の空白正規化版
  (切り詰めなし)」に訂正 (実装は一度も先頭 N 文字への切り詰めをしていなかった)
- `plan-review-<session_id>.txt` / `reviews/<session_id>.txt` が実際には
  session_id の先頭 8 文字 / 16 文字だけを使うことを明記
- **待ち時間の絶対上限を明記**: exitplan-review は env を上限まで伸ばした場合
  1 ラウンド最大 26 分 (`hooks.json` のハード上限)、既定 `EXTERNAL_AI_REVIEW_MAX=2`
  なら最大 52 分。post-implementation-review の Stop は 1 回あたり最大 690 秒
  (約 11 分 30 秒、`hooks.json` のハード上限)
- **`claude -p` (headless) / CI での無効化を推奨する節を追加**。待ち時間がそのまま
  自動化の所要時間に乗る点と、Cursor/Codex の課金が実行回数に比例して積み上がる点の
  2 つを理由に明記
- **POSIX 限定 (Windows 非対応) を明記**。`exitplan-review` / `post-implementation-review`
  は `fcntl.flock` (状態排他) と `os.killpg` (外部 CLI 停止) に依存し、`fcntl` は
  Windows に存在しないモジュールのため起動直後の import で例外になる (`main()` を
  囲む try/except より前で失敗するため fail-open しない)。`explore-parallel` は
  この 2 つに依存しない軽量な実装 (`os.kill` ベース) だが Windows での動作は未検証と
  明記した
- ファイル構成 / 動作サマリ / 環境変数表を 1. 2. の出力形式変更に合わせて更新

### 4. post-implementation-review: 未対応 CLI での自動 fail-closed (Codex R1 P1)

1. の変更だけでは、2.1.163 未満の CLI で plugin を更新した既存ユーザーが
`EXTERNAL_AI_POST_REVIEW_MODE=block` という新しい opt-in の存在を知らない限り、
`additionalContext` が黙って無視されレビュー指摘が届かないまま Stop してしまう。
しかも `_run_review` は指摘を組み立てた時点で既に `state.complete_claim(...)` を
呼んでいるため、この指摘は再試行されず永久に失われる (Codex PR #69 R1 レビュー指摘)。

- **`EXTERNAL_AI_POST_REVIEW_MODE` を 3 値に拡張**: `block` (明示) / `context`
  (明示。版数判定を飛ばす、利用者の責任) / それ以外 (`auto` 明示・未設定・未知の値)。
  `auto` は実行中の Claude Code の版数を検出し、2.1.163 以上なら `context`、
  **未満または検出できなければ自動的に `block` に fail-closed する** (指摘を Claude に
  届かないまま失う方向には倒さない。コストは legacy 表示に戻るだけ)
- **版数検出は 3 段** (`_claude_code_version()`): (a) 環境変数 `CLAUDE_CODE_VERSION`、
  (b) 環境変数 `CLAUDE_CODE_EXECPATH` のパス要素のうち版数だけの文字列、(c)
  `claude --version` の subprocess 実行 (timeout 3秒)。判定結果はプロセス内で
  1 回だけ計算してキャッシュする (state ファイルへの永続化はしない)
- **`llms-docs:researching-claude-docs` で公式ドキュメントを逐語確認した結果、(a)(b)
  はいずれも hooks 向けの公式契約の外側にあると判明した**: `CLAUDE_CODE_VERSION` と
  いう変数名自体は公式 Claude Code settings reference (`policyHelper` 節) に存在するが
  Enterprise の managed settings 解決ヘルパー専用で、hook プロセスへの注入は明記され
  ていない。`CLAUDE_CODE_EXECPATH` は `hooks` / `hooks-guide` / `env-vars` /
  `settings-reference` / `plugins-reference` を含む公式コーパス全体でゼロヒットの
  未文書化の内部実装詳細 (実機観測: `~/.local/share/claude/versions/<version>/claude`
  形)。このため (c) の `claude --version` subprocess 実行を、最終的な信頼できる
  フォールバックとして必ず残す設計にした ((a)(b) の形式が将来変わっても「版数が
  分かる」経路自体は失われない)
- 版数を理由に auto 解決が `block` に倒れたときだけ、`systemMessage` に
  「(Claude Code <版数 または 不明> は Stop の additionalContext 非対応のため block で
  差し戻し)」を付記する。明示 `MODE=block` ではこの付記文を混ぜない (利用者が意図して
  選んだモードに版数起因の言い訳を添えると、「なぜ block なのか」の説明が矛盾して見える)
- **Stop の待ち時間の絶対上限が 674 秒 → 677 秒に変化** (`claude --version` の
  timeout 3秒が新たに worst case に加わるため。`hooks.json` 側の Stop timeout
  690秒はそのままで収まる。`tests/test_review_set.py::TestTimeoutBudgets` を
  この 3秒込みの式に更新した)
- テストは実機の `claude` を起動しない (版数検出は `subprocess.run` を mock する)。
  既存の `TestOutputMode` を含む全テストは `CLAUDE_CODE_VERSION` を対応版数に固定する
  fixture (`tests/_testutil.py::PINNED_VERSION_ENV`) の下で走るため、実行環境で
  実際に動いている Claude Code の版数に依存しない

### テスト

累計 **426 件**。直前の記録 (399 件) は本 batch 内の後続 commit (通知文のモード分岐
修正) で追加した回帰テスト 2 件
(`test_default_mode_notice_does_not_claim_claude_was_asked` /
`test_block_mode_notice_claims_claude_was_asked`) が反映されておらず実際は
401 件だった (この節で訂正)。そこからの正味の増分は post-implementation-review
+25: `test_version_detect.py` 16 新設 (版数検出 3 段の単体テスト)、
`TestVersionAwareMode` 9 新設 (auto 解決の分岐・通知文・実検出経路の結合テスト)。
exitplan-review (70) / explore-parallel (11) / `_common` (82) は変更していない
ため件数不変。

## 0.7.0

**2026-08 内部バックログ精査の修正 batch (誤帰属・無効時の無駄な処理・
セッション累積漏れ・DX)。挙動変更を含むので minor bump。**

### post-implementation-review: git status 失敗時の誤帰属を修正

`gitscan.status_snapshot` は git status の失敗 (timeout / 非 0 終了) や
`MAX_SNAPSHOT_ENTRIES` 超過 (不完全) の際に `{}` を返しており、Bash 実行前後の
スナップショット比較 (`changed_between`) が「空」と「本当は全件変化した」を
区別できなかった。片方が失敗すると、もう片方の全エントリ (他セッション・
他人の変更を含む) が誤って pending に積まれていた。失敗/不完全のどちらも
`None` を返すよう変更し、pre/post いずれかが `None` なら属性付けを断念する。

### post-implementation-review: 無効化 / cursor 不在時の無駄な git・state 処理を削減

`handle_pre_tool` / `handle_post_tool` が `bash_tracking_enabled()` しか
見ておらず、`EXTERNAL_AI_POST_REVIEW=0` や cursor 未インストールの環境でも
Bash/Edit のたびに git status と state 書込が走っていた。両関数の先頭で
`review_enabled()` と `cursor.is_available()` を確認して即 return するよう
変更。加えて `claim_pending` / `pending_count` / `last_review_at` は
state ファイルが一度も無いセッションを開かなくなった (以前は呼ぶだけで
「編集ゼロの空 state」が生成されていた)。

**開示**: 0.6.0 までは無効化中でも pending への記録自体は続いており、
セッション途中で `EXTERNAL_AI_POST_REVIEW=1` に切り替えると無効化中の
編集も遡ってレビュー対象になっていた。0.7.0 は無効化中は記録そのものを
止めるため、この遡及は起きなくなる (チケットが要求した挙動どおりだが、
チケット本文には明記されていなかった副作用として記載)。

### exitplan-review: `EXTERNAL_AI_REVIEW_MAX` をプラン単位にした (破壊的変更寄り)

マーカーが単一の (hash, count) しか持てず、count は block のたびに +1 され
プランが変わっても戻らなかった。長いセッションで無関係な別プランの block が
積み重なると、以後**すべての**プランがレビュー無しで通ってしまっていた
(README の「セッション×プラン単位」という説明と実装が乖離していた)。

マーカーを JSON 化し `{hash: {count, reserved_at}}` のプラン単位に変更。
上限判定は完全一致の hash ごとに独立する。付随して:

- **仮予約の TTL 回収**: hook が harness timeout で kill されると、確定
  (block/所見注入) も解放 (release) もされない仮予約が残っていた。
  `RESERVATION_TTL_SEC` (両レビュアーの timeout 上限 + 300 秒) 経過後に
  未確定の予約だけを回収する
- **エントリ数の上限**: 1 セッションが記録するプラン数を 50 件に制限し、
  超過分は古い順に捨てる
- **GC**: `plan-review-markers/` と `plan-review-*.txt` (0.6.0 以前の形式を
  含む) を mtime 48 時間で掃除する (post-implementation-review と同じ方式)

**開示 (破壊的変更寄り)**: プラン単位化の帰結として、`EXTERNAL_AI_REVIEW_MAX`
は**もはや「差し戻し→修正→再 ExitPlanMode」という往復の総回数を縛らない**。
修正のたびにプラン本文の hash が変わるため、新しいプランとして毎回フルの
予算が与えられる。0.6.0 までの「セッション累積」はこの往復を打ち止めに
できていたが、無関係な別プランを巻き込む副作用があったため、0.7.0 では
副作用の除去を優先しこの上限機能を受け入れた (README の待ち時間見積りを
書き換え済み)。

### 既知の未対応 (別途起票)

**pending に記録してから Stop までの間にそのファイルが commit されると、差分が空になり
レビューされないまま消費される。** 差分の基点を記録時点の commit にずらす修正を一度入れたが、
その方式では「記録から Stop までの間にそのパスを通過した全ての変更」が差分に載ることが
マージ前レビューで判明したため取り下げた。単一のセッションが作業中に pull しただけでも
成立し、この plugin は差分を外部の AI CLI に送るため、他人が書いた行が外部へ出る。

基点を過去にずらす方向では自分の変更と他者の変更を分離できないので、記録時点の内容そのものを
退避して比較する方式などへ設計をやり直す必要がある。**送信範囲が広がる側には倒さない**
(差分が取れないなら送らない) 方針は維持する。

### DX: テストディレクトリの単体指定と flaky テストの修正

`hooks/*/tests/__init__.py` (4 ディレクトリ全て) が `_testutil` 等の共有
ヘルパーをトップレベル名で import する構成のため、`python3 -m unittest
tests.test_x.Class.method` のような単体指定や pytest のノード ID で
`ModuleNotFoundError` になっていた。各 `__init__.py` に自分のディレクトリを
sys.path へ足す処理を追加し解消。

`hooks/_common/tests/test_subproc.py::TestNormalExitCleanup::test_normal_exit_without_leftovers_is_not_delayed`
は wall-clock (elapsed < 0.5秒) で「待っていない」を測っていたため、
プロセス起動オーバヘッド自体が閾値に近い環境で flaky だった (実測 0.511 秒で
fail)。状態遷移の観測 (`kill_process_group` が呼ばれていないことを直接検証)
に置換し、時間に依存しないようにした。

## 0.6.0

**離脱率低減: 3 機能を独立に切れるスイッチ + timeout の環境変数化 + 完了通知 + 頻度制御**
(2026-08 内部バックログの離脱率低減 batch)。既定 timeout を短縮するので
挙動が変わる。機能追加を含むので minor bump。

### 0. 環境変数の命名規則を統一

`EXTERNAL_AI_<機能>` が on/off、`EXTERNAL_AI_<機能>_<設定>` がその機能の設定。`<機能>` は
hook ディレクトリ名に 1:1 対応 (`EXPLORE_PARALLEL` / `PLAN_REVIEW` / `POST_REVIEW`)。
解釈は新設の `hooks/_common/settings.py` に集約し、3 hook で同じ規則にした:

- **不正な値は既定値に倒す** (fail-open)。タイプミスでレビューが黙って全停止するより、
  既定で動き続けるほうが事故が小さい
- **`duration()` だけは上限で clamp する**。hook timeout は `hooks.json` の静的値なので、
  超える値を許すとハーネスの kill が先に来て後始末 (枠を戻す / pending を戻す) に到達しない
- `duration()` の `0` は「無効化」ではなく既定値扱い。「即 timeout」と「無効」の両方に
  読める設定を作らない (無効化は on/off スイッチの仕事)

**既存の変数は据置**。`EXTERNAL_AI_REVIEW_MAX` / `EXTERNAL_AI_POST_REVIEW` /
`EXTERNAL_AI_POST_REVIEW_{BASH_TRACKING,EXCLUDE,EXCLUDE_DEFAULTS,CODE_ONLY,MAX}` は
名前も意味も変えていない。

### 1. 3 機能を独立に切れるスイッチ

| 変数 | 既定 | 対象 |
|---|---|---|
| `EXTERNAL_AI_EXPLORE_PARALLEL` | `1` | explore-parallel (**新設**。0.5.0 まではスイッチが皆無で、`cursor` を PATH から外す以外に止める手段が無かった) |
| `EXTERNAL_AI_PLAN_REVIEW` | `1` | exitplan-review (**新設**) |
| `EXTERNAL_AI_POST_REVIEW` | `1` | post-implementation-review (既存) |

- `EXTERNAL_AI_REVIEW_MAX=0` の後方互換は維持。ただし `EXTERNAL_AI_PLAN_REVIEW` とは
  **AND** で効く (新スイッチが勝つ形にはしない)。`EXTERNAL_AI_REVIEW_MAX` は撤廃済みの
  別名ではなく**現役の回数予算**で、`0` に「1 回も許さない」という固有の意味があるため。
  post-implementation-review 側の `EXTERNAL_AI_POST_REVIEW_MAX` は 0.3.0 で撤廃済みの
  死んだ別名なので、従来どおり新しい変数が勝つ (扱いが違う理由をコードに明記した)
- explore-parallel で止まるのは **pre (起動側) だけ**。post (結果回収) は常に動かす。
  post も止めると、直前のターンで起動済みの cursor と pid / 結果ファイルが孤児になる
  (無効化した瞬間だけ起きるので気付きにくい)。何も起動していなければ post は元から no-op
- プロジェクト単位の on/off は `.claude/settings.json` の `env` に書く手順を README に
  記載した。公式 `env` は「Set environment variables for every session and for the
  subprocesses Claude Code starts from it」で、hook コマンドはその subprocess に含まれる
  (`CLAUDECODE` / `CLAUDE_CODE_SUBPROCESS_ENV_SCRUB` の説明が hook を名指ししている)。
  **project / local settings の `env` が効くのは workspace を trust した後か `-p` 起動時**
  という条件も併記。マーカーファイル読み込みの独自機構は実装しない (二重機構を避ける)

### 2. exitplan-review: 待ち時間の制御と完了通知

0.5.0 は承認前に最悪 52 分ブロックしえた (codex 1500s × `EXTERNAL_AI_REVIEW_MAX` 2 回) 上に、
進捗も結果も利用者に出ていなかった。

- **既定 timeout を変更 (挙動変更)**: codex **1500s → 600s**、cursor 600s は据置。
  レビュアーは並列なので承認前の待ちは最悪 `2 × 25 分 = 50 分` から `2 × 10 分 = 20 分` になる。
  `EXTERNAL_AI_PLAN_REVIEW_TIMEOUT` で両レビュアー一括変更 (上限 1500s = 従来値)
- `EXTERNAL_AI_PLAN_REVIEW_REVIEWERS=cursor,codex` でレビュアーを選択。
  **事前チェックと実行で同じ集合を使う** (`selected_reviewers()` に一本化)。別々に計算すると、
  1 つも走らない集合のために `reserve_slot` が枠を消費して以後素通りになる。未知の名前だけを
  指定した場合 (`codx` のタイプミス) は既定の全件へ fallback せず no-op にし、通知を出す
- `EXTERNAL_AI_PLAN_REVIEW_MODE=context` で**非ブロック運用** (opt-in、既定は `block` のまま)。
  `decision: block` の代わりに `hookSpecificOutput.additionalContext` で所見だけ渡す。
  公式の PreToolUse decision control に「`additionalContext`: String added to Claude's
  context alongside the tool result.」と収載されている
  (ページ内の簡約 "Key fields" 表には出てこないが、そちらは要約であって権威ある一覧ではない)
- **`permissionDecision` は意図的に省く**。`"allow"` は **ExitPlanMode の承認ゲートそのものを
  飛ばす** — この tool は「プランを利用者に見せて承認を取る」ためのものなので、hook が allow を
  返すと利用者がプランを見ないまま実装に入る (docs が `"allow"` に `updatedInput` との組を
  要求しているのもこの経路)。`"defer"` は "Ignored when `permissionDecision` is `\"defer\"`" で
  肝心の `additionalContext` が無視される。省略すれば承認フローを残したまま所見だけ入る
- ただし**「`permissionDecision` を省いて `additionalContext` だけ返す」形を直接述べた記述は
  docs に無い** (明示的に探して不在を確認)。最も近いのは "Other exit codes" の "Each field the
  event supports is honored, including `permissionDecision`, `additionalContext`, ..." で、
  根拠にはなるが保証ではない。仕様として断定せず、既定を `block` に据え置いた理由でもある
- **完了時に `systemMessage` で所要時間と結果を出す**。
  `[exitplan-review] クロスレビュー完了 (4分12秒): codex=clean, cursor=指摘あり → プランを差し戻し`。
  `log()` の stderr は exit 0 の hook では debug log 止まりで利用者に届かない。
  通知にレビュー本文・diff・外部 AI の生出力は入れない (方針は `hooks/_common/notify.py`)
- `DEFAULT_MAX_REVIEWS` は **2 のまま**。timeout 短縮で最悪 20 分まで下がっており、
  2 回目は「修正後のプラン」を見る回で機能の主目的そのもの。10 分で足りる利用者は
  `EXTERNAL_AI_REVIEW_MAX=1` を設定する (README に明記)
- stdout に JSON を 2 つ書かないよう、通知は溜めて `emit()` で 1 回だけ出す

### 3. post-implementation-review: timeout 短縮と完了通知

- **既定 timeout を変更 (挙動変更)**: cursor **600s → 300s**。Stop は編集のあった全ターンで
  発火するので待ち時間の期待値が体感を決める。`EXTERNAL_AI_POST_REVIEW_TIMEOUT` で変更可
  (上限 600s = 従来値)
- **`state.IN_FLIGHT_TTL_SEC` の導出元を既定値から上限へ変更** (`cursor.MAX_TIMEOUT_SEC + 300`
  = 900s で結果的に同値)。既定値から導くと、timeout を短く設定したセッションが、長く設定した
  別セッションの in-flight を「TTL 超過」とみなして横取りする。TTL は全セッションで同一である
  必要がある
- 同じ理由で、hooks.json の hook timeout に対する予算テストも**既定値ではなく上限**で
  検証するように変更した (`test_cli_timeout.py::TestTimeoutBudget` /
  `test_review_set.py::TestTimeoutBudgets`)。既定値のままだと「env を上限まで設定した
  最悪ケース」を誰も守らなくなる
- **レビューを走らせたターンは `systemMessage` で所要時間・ファイル数・結果を出す**。
  `[post-implementation-review] 差分レビュー完了 (3分41秒, 4 ファイル) → 指摘あり (Claude に対応を依頼しました)`。
  既存の除外・繰り越し通知と同じ `systemMessage` にまとめる (block 時は `decision` と同居)。
  編集 0 件のターンは従来どおり無出力
- **`hooks.json` は変更していない**。既定を下げたぶん hook timeout も下げると env で
  伸ばせる上限を塞いでしまう。ceiling は現行の予算式に収まる (ExitPlanMode: 1500 + 15 < 1560、
  Stop: git 59 + cursor 600 + kill 15 = 674 < 690)

### 4. post-implementation-review: レビュー頻度としきい値

編集があれば差分サイズに関係なく毎ターン有料レビューが走っていた (typo 1 行でも)。

| 変数 | 既定 | 意味 |
|---|---|---|
| `EXTERNAL_AI_POST_REVIEW_MIN_LINES` | `0` (無効) | 送る diff の変更行数がこれ未満なら見送り |
| `EXTERNAL_AI_POST_REVIEW_COOLDOWN_SEC` | `0` (無効) | 前回レビュー**完了**から N 秒未満なら見送り (セッション単位) |

- **どちらの見送りも pending を消費しない**。cooldown は `claim_pending()` の**前**に判定して
  claim 自体を行わず、min-lines は diff を見ないと行数が分からないので claim 後に
  `restore_claim()` で戻す (cursor 失敗時と同じ経路。hash も記録しない)。貯まった変更は
  次に走るレビューへまとめて載る
- **min-lines は「そのターンの gate」であって遅延キューではない**: しきい値未満の編集で
  セッションを終えると、そのファイルは追加の編集が来るまでレビューされない。pending の
  タイムスタンプは `setdefault(p, now)` で再投入のたびに更新されるため、経過時間で開放弁を
  作ろうとすると「変更の古さ」ではなく「最後に積まれてからのターン数」を測ることになる。
  0 (無効) を既定にし、トレードオフを README に明記した上で意図的に採用した挙動
- `last_review_at` を状態ファイルに追加。`_normalize()` は dict のキーだけをループしていたため、
  スカラーを足すだけだと読むたびに 0 に戻って cooldown が永久に効かない (明示的に引き継ぐ)
- 行数カウントのヘッダ判定は **末尾の空白を含めて** `--- ` / `+++ ` で見る。unified diff の
  ファイルヘッダは必ずパスの前に空白が入るが、`--` で始まる中身の行 (CLI オプションの説明、
  SQL コメント等) を削除すると `---quiet` になる。空白を見ないとそういう差分が 0 行と
  数えられ、しきい値に引っかかって実質的な変更が黙って skip される
- pending が空のターンでは cooldown 通知を出さない (毎ターン出ると通知自体が読まれなくなる)
- 「docs / 設定ファイルだけの差分を skip」は既存の `EXTERNAL_AI_POST_REVIEW_CODE_ONLY` /
  `EXTERNAL_AI_POST_REVIEW_EXCLUDE` で足りるため新設しない (変数名の氾濫を避ける)。
  README のコスト節から誘導する
- README に**コストの目安**を追加。hook ごとの起動タイミングと 1 セッションあたりの回数
  (post-implementation-review だけがターン数に比例して上限なし) を明記した

### 5. PR レビュー (敵対的レビュー) の反映

- **変更行数のカウントを接頭辞判定から hunk 基準に変更**。`-- コメント` (SQL / Lua /
  Haskell) を削除した行は `--- コメント` に、`++ 何か` を追加した行は `+++ 何か` になり、
  ファイルヘッダと**接頭辞では原理的に区別できない**。`"---"` → `"--- "` と直しても
  「空白付きコメント」という最も普通の書き方が落ちたままだった (実測 3 行中 0 行)。
  `sections` の 1 要素は 1 ファイル分の diff なので、**最初の `@@` 以降だけを数える**のが
  唯一正確。`MIN_LINES` 既定 0 のため既定利用者への影響は無いが、有効化時に
  「コメント行だけ消したターン」が黙って skip されていた
- **`EXTERNAL_AI_REVIEW_MAX` 上限到達を `systemMessage` で通知**。上限に達したターンは
  stdout が完全に無出力で、利用者から見ると「レビューが動かなくなった」と区別が付かなかった
  — この batch が潰そうとしている「無言」そのものだった。`reserve_slot()` が
  「上限到達」と「同一プランの再確認」を返り値で区別し、前者だけ通知する
  (後者は結果が変わらないので黙る)
- **`settings.count()` を `float()` 経由に変更**。`int("1800.0")` / `int("6e2")` は
  `ValueError` になるため、`EXTERNAL_AI_POST_REVIEW_COOLDOWN_SEC=1800.0` が既定 (= 0 =
  無効) に落ち、**設定したつもりの抑制が黙って効かない**状態だった。`duration()` は同じ
  文字列を受け付けるので解釈が変数ごとに食い違ってもいた
- `COLLECT_BUDGET_SEC` のコメントが git 予算を過少計上していた (`symlink_map` の
  `ls-files` が抜けていた) のを実際の式 (59s) に合わせた。予算自体は変更なし
- README の `EXTERNAL_AI_REVIEW_MAX` の説明を「最大ブロック回数」→「最大レビュー回数」に。
  `MODE=context` では差し戻さないので、ブロック回数という表現と実際の意味がずれていた

### 6. PR の外部レビュー指摘の反映 (設定値の検証 / claim の復元保証)

- **`nan` / `inf` を設定値として弾く**。`float()` は `nan` / `inf` / `-inf` /
  `Infinity` を大文字小文字を問わず受理する。`nan` は **NaN との比較が常に False** な
  ため `duration()` の `parsed <= 0` を素通りし、`min(nan, maximum)` も NaN のまま
  `Popen.communicate(timeout=nan)` へ渡って `ValueError` になっていた。`count()` 側も
  `float()` 経由に変えた際に `int(nan)` (ValueError) / `int(inf)` (OverflowError) が
  try の外へ抜ける穴ができていた。判定は `_finite()` に一本化し、両方から使う
- **claim の復元を例外に対して保証**。`_review_claim()` を「claim を取って必ず後始末する
  薄い外枠」と「実処理 (`_run_review()`)」に分割し、実処理から出た**あらゆる例外**で
  `restore_claim()` を通すようにした。従来は claim 取得後に例外が出ると in-flight に
  残ったまま hook が死に、`__main__` の fail-open はプロセスを守るだけで状態を戻さない
  ため、TTL (900s) 超過まで pending が戻らず**レビューが 15 分沈黙**していた。
  上記の非有限 timeout はその一経路にすぎず、**例外の出どころを 1 つずつ塞ぐより
  「claim は必ず戻る」を構造で保証するほうが強い**という判断
- 復元は claim 全件に対して行う。レビュー済みのものが混ざっても hash 一致で次回の
  `_collect_diffs` が落とすので二重レビューにはならず、除外済みパスが戻っても除外は
  claim のたびに再適用されるので外部に送られることはない

- **`count()` が小数を黙って切り捨てるのをやめ、既定値へ倒すようにした**。
  `EXTERNAL_AI_REVIEW_MAX=0.5` が `int()` で `0` になり、**この関数の `0` は「無効化」
  という特別な意味を持つ**ため、打ち間違いが「既定で動く」でも「エラーで気付く」でも
  なく **黙ってプランレビューが消える** に着地していた。cooldown / 最小行数も同様に
  短縮・無効化されていた。判定は「値が整数か」であって「表記が整数か」ではないので、
  `600.0` / `6e2` / `2.0` は引き続き受理する
- `count()` の入力検証は 3 段になった (先に落ちたものが勝つ): **1.** 有限か
  (`_finite`: 未設定 / 非数値 / `nan` / `inf` → 既定値) → **2.** 整数か
  (`is_integer`: `0.5` `1.5` → 既定値) → **3.** 範囲 (`max(0, ...)`: 負数 → `0`)。
  順序と各段の役割を docstring に表で残した
- **`duration()` は小数を受理し続ける** (2 段目を持たない)。timeout には秒の小数指定に
  意味があり、かつ 0 以下を既定へ倒すので `count()` と同種の事故が起きないため。
  両者の扱いが違う理由は双方のコメントに明記した

- **`EXTERNAL_AI_REVIEW_MAX` の説明と最悪ケース見積もりを実装に合わせた (docs のみ)**。
  この上限が数えているのは **「指摘ありで返ってきた回数」だけ** で、指摘なし
  (`REVIEW_CLEAN`) とレビュアー失敗は `release_slot()` が枠を戻すのでカウントされない。
  README は「承認前の待ちは最悪 `REVIEW_MAX` × timeout = 20 分」と書いていたが、
  **プラン内容を変えれば上限に達していなくても毎回レビューが走る**ので、
  セッション全体の総待ち時間に上限は無い。「プラン 1 本あたりの待ち」「差し戻しの
  往復の上限」「セッション全体 (上限なし)」を分けて書き直し、総量を抑える手段
  (timeout / レビュアー選択 / 無効化) へ誘導するようにした。コスト表の
  exitplan-review の行も「最大 `REVIEW_MAX` 回」→「上限なし」に訂正
- **実装は変えていない**。枠を戻すのは意図的な設計で、完了した試行を数えると
  「別のプランで 2 回 clean だった利用者が、その後の異なるプランでレビューを
  受けられない」という後退になる。レビューはプランごとに走るものなので、
  上限は「差し戻しの往復で前に進まなくなる」ことだけを守るのが正しい。
  この意図と帰結を `release_slot()` の docstring にも残した
- 実際の意味を `tests/test_settings_flow.py::TestWhatTheBudgetActuallyCaps` で固定
  (指摘なし・失敗は枠を消費しない / 指摘ありだけが数えられ上限で止まる)。
  docs が再び実装から乖離したらテストが落ちる

### 既知の未対応 (別途起票)

**PreToolUse の top-level `decision` / `reason` は docs 上 deprecated** で、
`"block"` → `hookSpecificOutput.permissionDecision: "deny"` へのマッピングが明記されている。
exitplan-review の既定 block 経路は 0.2.0 からこの deprecated 形で動いており、本 batch
(DX 改善) の範囲を超えるため移行していない。移行は core の差し戻し経路を触るので、実機検証を
伴う独立の変更として扱うべき。**PostToolUse / Stop の top-level `decision` / `reason` は現行
フォーマットのまま**なので post-implementation-review 側は対象外。

### 見送ったもの

- **`async: true` / `asyncRewake` による非ブロック Stop** (当初案の 1 つ) — **実装しない**。
  公式 docs を逐語確認したところ、これらは hook の JSON 出力ではなく `type: "command"`
  ハンドラの**設定**フィールドで、かつ「Async hooks can't block or control Claude's behavior:
  response fields like `decision`, `permissionDecision`, and `continue` have no effect」と
  明記されている。この hook の中核は `decision: "block"` による差し戻しなので、async 化すると
  機能が無効になる。対応イベントの一覧 (Stop が対象か) も docs に記載が無い

### テスト

- `hooks/_common/tests/test_settings.py` (新規) — パーサの解釈規則と通知の書式を網羅
- `hooks/explore-parallel/tests/test_disable_switch.py` (新規) — スイッチ + 「post は止めない」
- `hooks/exitplan-review/tests/test_settings_flow.py` (新規) — スイッチ / AND / レビュアー選択 /
  context モード / 完了通知
- `hooks/post-implementation-review/tests/test_throttle_flow.py` (新規) — min-lines / cooldown /
  完了通知 / timeout 解決 / 無効化スイッチ
- 各項目に**「env 未設定なら 0.5.0 と同じ挙動」の回帰テスト**を置いた
- 3 hook のテスト基底クラスが `EXTERNAL_AI_` **接頭辞で環境変数を一掃**するようにした。
  個別に列挙する方式だと変数が増えるたびに漏れ、開発者 shell の設定で「未設定時」の
  回帰テストが嘘になる

## 0.5.0

**post-implementation-review: 機密・非コードファイルを外部に送らない除外機構 + diff 予算を
ファイル単位に変更 (切り落としたファイルをレビュー済みにしない)** (2026-08 精査バックログ)。
送信内容が変わるので minor bump。

### 1. 外部に送らないファイルの除外

0.4.1 までは編集パス全件の HEAD 基準 diff (untracked は全文) を Cursor に渡し、除外は
gitignore 済みのみだった。tracked の `.env` / `*.pem` / 認証情報、議事録や顧客メールの
`.txt` も外部 AI に送られていた。

- 新設 `hooks/post-implementation-review/exclusion.py`。判定は次の順で、先に当たったものが勝つ:
  0. **`EXTERNAL_AI_POST_REVIEW_EXCLUDE` の `!glob`** (否定) に当たれば必ず送る
  1. **既定除外** — glob: `.env` `.env.*` `*.env` `.envrc` / `*.pem` `*.key` `*.p12` `*.pfx`
     `*.p8` `*.jks` `*.keystore` `*.ppk` `*.gpg` `*.pgp` `*.asc` `*.kdbx` / `id_rsa*` `id_dsa*`
     `id_ecdsa*` `id_ed25519*` / `*service-account*.json` `*service_account*.json` `kubeconfig*`
     `*.ovpn` / `.htpasswd` `*.htpasswd` `.netrc` `_netrc` `.npmrc` `.pypirc` `.pgpass`
     `.git-credentials` / `*.tfstate` `*.tfstate.*` `*.tfvars` `*.tfvars.*`。
     語: `secret` `secrets` `credential` `credentials` をパス (ディレクトリ名含む) に**単語として**
     含む (`EXTERNAL_AI_POST_REVIEW_EXCLUDE_DEFAULTS=0` で無効化可)
  2. **`EXTERNAL_AI_POST_REVIEW_EXCLUDE`** — カンマ区切りの追加 glob (`dir/` は `dir/*`、先頭の
     `./` `/` は無視、brace 展開は非対応)
  3. **`EXTERNAL_AI_POST_REVIEW_CODE_ONLY=1`** — 文書 / データ / メール / 画像・音声・動画 /
     アーカイブの拡張子を外す (一覧は README)。JSON / YAML / TOML / XML / HTML / CSS と
     拡張子無しのファイルはコード扱いで残す
- glob は basename と作業ツリー相対パスの両方に、大文字小文字を区別せず当てる。`fnmatch` の
  `*` は `/` にもマッチするので `docs/*` は深い階層も拾う。symlink は **lexical なパス**
  (作業ツリー root だけ realpath で同定し、配下の symlink 構成要素名はそのまま残す) と実体
  (realpath。git に渡すのもこれ) の両方で判定し、どちらかが当たれば除外する。同じ実体が
  別名で複数回 claim されていても全部の名前を見てから判定する。通知には当たった名前を出す。
  lexical 判定は Codex PR レビュー R1 P1 の反映: `credentials/` → `ordinary/` のような symlink
  ディレクトリ経由の claim は realpath でも親だけの realpath でも `ordinary/data.json` になり、
  `credentials` が判定から消えていた。root の別名 (`/tmp` → `/private/tmp`、symlink された
  親ディレクトリ) は引き続き realpath で吸収する
- **symlink 経由の別名も生成して判定する** (Codex PR レビュー R2 P1): Bash 経由の変更は
  pre/post の `git status` 比較で拾うため実体名 (`ordinary/data.json`) しか claim に入らず、
  `sed -i credentials/data.json` の差分が lexical 判定をすり抜けていた。`gitscan.symlink_map`
  が作業ツリー内の symlink (tracked は index の mode 120000、untracked は root から 3 階層までの
  scandir、5000 エントリ / 500 件で打ち切り) を列挙し、`exclusion.expand_aliases` が実体パスが
  symlink の target 配下なら `link + 残り` の別名 (chained も、1 ファイル 32 件まで) を作る。
  実体・lexical・別名のどれかが当たれば除外。Bash コマンド文字列の operand から別名を拾う方式は
  解析が脆いので採らない。symlink が無い repo では候補が増えず挙動は不変。git の symlink 一覧
  (ls-files 10s) を Stop の git 予算式に追加 (59s、cursor 615s と合わせて 690s 以内)
- **判断**: 既定は「名前からして機密」なものに限定した。`*token*` / `*password*` は
  tokenizer / password_validator などのコードを巻き込むため入れず、`id_*` も
  `id_generator.py` を拾うので SSH 鍵の実名 (`id_rsa*` 等) に限定。チケット案の `*secret*` /
  `*credential*` glob は `secretary.py` / `secretsanta.ts` / `nosecret` まで拾う (L2 レビュー)
  ため、英数字以外で区切られた単語としてだけ当てる方式に変えた。それでも
  `credentials-service/main.go` のようにディレクトリ名が当たると配下のコードが丸ごと永久に
  未レビューになるので、`!glob` で個別に戻せるようにした (既定の無効化スイッチは全既定を
  失うので逃げ道としては粗い)
- **除外は恒久**: `_resolve_paths` で作業ツリー外パスと同じく claim から落とし、pending にも
  reviewed にも残さない。`MAX_REVIEW_PATHS` の手前で落とすので枠を食わず、overflow として
  pending に戻ることもない。0.4.1 以前が state に積んだ機密パスも次の Stop で落ちる
- 除外したターンは `systemMessage` (Stop でも有効な公式の共通フィールド。block 時は
  `decision` / `reason` と同居) と stderr に件数・ファイル名・理由 (当たったパターン) を出す。
  内容は出さない。他 plugin (sensitive-files-guardrail 等) には依存しない

### 2. diff 予算をファイル単位に変更

結合テキストを `MAX_DIFF_BYTES=40000` で末尾から切る方式だったため、切り落とされた
ファイルの hash も `complete_claim` で記録され、Cursor が一度も見ていないファイルが
「レビュー済み」になって内容が変わるまで再掲されなかった。

- `_collect_diffs` がファイル (セクション) 単位で予算に積む。収まらないファイルは**送らずに
  pending へ戻し、hash を記録しない** (次ターンにそのまま再掲)。後続の小さいファイルは
  予算が残っていれば送る (first-fit)
- 1 ファイルが `MAX_FILE_DIFF_BYTES=32000` を超える場合だけ先頭を行境界で切り
  `(truncated for review: ...)` を明示して送り、**この場合のみ** hash (全文で計算) を記録する。
  32 KB (合計の 80%) にしたのは、切り詰めは「その diff の末尾を二度と見ない」恒久的な損失で
  繰り越しは次ターンまでの遅延に過ぎないため、1 ファイルはなるべく丸ごと送る側に倒した
  (チケット例示の 16 KB だと 30 KB の diff が半分しか見えない)
- `_resolve_paths` がパスをソートせず **claim 順 (= pending に積まれた順)** を保つよう変更。
  繰り越したパスは次ターンの pending 先頭に来るので、予算超過で繰り越されたファイルが
  新しい編集に毎回追い越されて永久に残らない (`MAX_FILE_DIFF_BYTES <= MAX_DIFF_BYTES` で
  先頭のファイルは必ず収まる)。繰り越しは claim 順 (予算超過 → 時間切れ → `MAX_REVIEW_PATHS`
  の overflow) で 1 回の `record_pending` に積み、`MAX_PENDING_PATHS` の上限超過は末尾 (新しい
  編集) から落とす (従来は先頭 = 繰り越し分から落としていた)
- 繰り越し・切り詰めも除外と同じく `systemMessage` / stderr で通知 (対象ファイル名のみ)
- README の「差分は 40 KB まで、超過分は truncate」を実装に合わせて書き換え。0.4.1 以前が
  「見ていないのに reviewed」として記録した hash は state に残る (pending に居残っていた分だけの
  狭い影響なので state の `v` は据え置き。該当ファイルは次に差分が変わった時点で再掲される)

### 3. git pathspec の literal 化と `--no-color` (L2 レビューで発見、0.2.0 からの潜在バグ)

- `gitscan._git` が渡すパスを git が **glob として解釈**していた (`*` `?` `[...]`)。
  `app/[id]/page.tsx` (Next.js の動的ルート) をこのセッションが編集すると `app/i/page.tsx` にも
  マッチし、別セッションが編集した (claim も除外判定も通っていない) ファイルの diff が同じ
  section に混入して cursor に送られていた。旧 state に残った `[.]env` のようなエントリが
  tracked の `.env` を拾う経路も同じ。除外機構の保証を成立させるため
  `git --literal-pathspecs` で全コマンドを起動する
- `git diff` に `--no-color` を付けた。`color.ui=always` / `color.diff=always` の環境では ANSI が
  本文に混ざり、レビュアーに渡す diff が汚れるうえ hash とバイト予算が狂っていた

### 4. docs

README (動作サマリ / 除外規則の節 / 環境変数表 / ファイル構成)、
`hooks/post-implementation-review/CLAUDE.md` (構成 / 復元表 / 除外と予算の節 / テスト表)。
`systemMessage` の表示は公式 docs (全イベント共通フィールド、Stop で discard されない)
に基づく。対話 UI 以外 (Agent SDK / `stream-json`) での表示は未確認のため、同じ内容を
stderr にも残している。

### テスト

累計 **265 件** (+79、post-implementation-review 102 → 181)。テストは git のグローバル /
システム設定を読まず (`GIT_CONFIG_GLOBAL=/dev/null` `GIT_CONFIG_NOSYSTEM=1`)、除外の環境変数を
中立値に固定して実行する (開発者 shell の `CODE_ONLY=1` や `color.ui=always` で揺れない)。

- `tests/test_exclusion.py` (新設 27 件): 既定 glob・語 34 種の除外 / コード 17 種の非除外
  (`id_generator.py` `tokenizer.py` `password_validator.py` `secretary.py` `secretsanta.ts`
  等) / 語境界 / 大文字小文字 / サブディレクトリ・ディレクトリ名 / 理由表記と当たった名前 /
  複数候補 / 追加 glob の加算と正規化 (`./` `/` `dir/` 空要素 `!`) / 異常パターンで例外なし /
  `*` の階層またぎ / 既定の無効化 / `!glob` が既定・追加 glob・CODE_ONLY に優先 /
  CODE_ONLY の拡張子 20 種と残す 14 種 / 真偽値 / `expand_aliases` (ディレクトリ・ファイル
  symlink の別名、構成要素単位の前方一致、chained、上限で打ち切り・終了、別名が除外に届く)
- `tests/test_stop_flow.py::TestExclusion` (15 件): 機密のみで cursor 不起動 + pending に
  残らない + systemMessage に内容が出ない / 機密 + コードでコードだけ送り次ターンに再掲しない /
  block 時の `decision` と `systemMessage` の同居 / 除外なしなら出力なし / 追加 glob /
  CODE_ONLY / Bash 経由で作った `.env` / 機密名の symlink / symlink ディレクトリ
  (`credentials/` → `ordinary/`) 経由の編集 / Bash 経由で `git status` が実体名しか返さない
  変更を tracked・untracked の symlink 別名で除外 / symlink の無い repo では Bash 経由の変更を
  従来どおり送る / 旧 state の機密パス / 枠を食わない / `!glob` で credentials ディレクトリ
  配下のコードを送る
- `tests/test_stop_flow.py::TestLiteralPathspecFlow` (2 件): `app/[id]/page.tsx` の編集に別
  セッションの `app/i/page.tsx` が混入しない / 旧 state の `[.]env` で tracked `.env` が漏れない
- `tests/test_stop_flow.py::TestByteBudgetFlow` (5 件): 30 KB × 2 で 2 件目が pending に
  戻り hash 未記録、次ターンでレビュー / 繰り越しが新しい編集に追い越されない / 予算超過と
  overflow の繰り越し順 / 単一 50 KB が切り詰め付きで送られ hash 記録 (末尾だけ変えても再掲) /
  cursor 失敗で両方 pending
- `tests/test_review_set.py`: `_resolve_paths` の claim 順維持・除外・symlink 両名 (実体が先に
  claim されても / alias root 経由でも / symlink ディレクトリ経由でも lexical 名で除外、実体名
  だけの claim も symlink 別名で除外、symlink が無ければ送る、`_lexical_relative` の構成要素
  保持)・枠非消費、Stop の git 予算式に symlink 一覧を追加、`_collect_diffs` の `ReviewBatch` 化、
  `TestByteBudget` (first-fit / 切り詰め / 上限の制約)、`_truncate_section` (上限内 / 行の
  途中に落ちる limit での行境界 / 1 行 / multibyte)
- `tests/test_gitscan.py`: literal pathspec (tracked / untracked の `[...]` 名、glob 風エントリが
  何にも当たらない) / `color.ui=always` でも ANSI が混ざらない / `symlink_map` (symlink 無し /
  tracked / untracked / ファイル symlink と階層下 / ツリー外は除外 / 深さ上限と tracked の例外 /
  件数・走査上限)
- `tests/test_state.py`: pending 上限は末尾から落とし繰り越し分を守る

## 0.4.1

**explore-parallel の cursor agent を読み取り専用 (`--mode plan`) で起動する** (2026-08 精査
バックログ)。挙動変更はこの 1 点のみ。

1. **explore-parallel が書込可能モードで cursor を起動していた** — `cursor agent --trust -p`
   で起動しており `--mode plan` が無かった。cursor-agent (2026.08.11) の help では `-p/--print`
   単独は「Has access to all tools, including write and shell」、`--mode plan` が
   「read-only/planning (no edits)」。読み取り専用の Explore の裏で、作業ツリーを書き換えうる
   agent が走る状態だった (exitplan-review / post-implementation-review は 0.2.0 から
   `--mode plan` 付きで、この 2 hook の挙動は変わらない)
2. **起動 argv を 3 hook で統一** — `hooks/_common/cursorcli.review_argv` を `readonly_argv` に
   改名し、explore-parallel もこれを使う。3 hook とも
   `cursor agent --trust --print --mode plan <prompt>` で起動する (待機方式は hook ごとに従来
   どおり: explore-parallel はバックグラウンド Popen + 結果ファイル、review 系は
   `subproc.run_for_output`)
3. `--sandbox enabled` は付けていない — cursor-agent 側の既定値と `--mode plan` との組み合わせを
   本環境で確認できていない (実機起動なしで判断)。必要になれば別 issue
4. docs: README (前提 / explore-parallel 動作サマリ / 設計原則 7「外部 AI は読み取り専用で
   起動する」/ ファイル構成)、`hooks/explore-parallel/CLAUDE.md` (テスト節・設計判断の履歴)

### テスト

累計 **186 件** (+9: explore-parallel 5 新設 / `_common` 3 / post-implementation-review 1)。
全て cursor / codex を起動せず、PATH 先頭の偽 CLI (bash script) で検証する。

- `explore-parallel/tests/test_cursor_launch.py` (新設。TMPDIR 隔離 + 偽 cursor。
  `state.BASE_DIR` が import 時に決まるため `cursor` / `state` をテストごとに読み直す):
  pre が `--mode plan` 付きで起動し Explore の prompt を最後の 1 引数で渡す / argv が
  `cursorcli.readonly_argv` と完全一致 / Explore 以外では起動しない / post が結果を
  `additionalContext` に注入し pid・結果ファイルを掃除する / post の待機上限 + poll 1 刻みが
  hooks.json の PostToolUse(Agent) timeout に収まる (他 hook と同じ予算テスト)
- `_common/tests/test_cursorcli.py`: `readonly_argv` の argv 契約 (`--print --mode plan`、
  フラグに見える本文も 1 引数のまま末尾)
- `post-implementation-review/tests/test_cursor_argv.py`: `review()` の argv
  (`--print --mode plan`) と diff の埋め込み (従来は `review()` を mock しており未検証だった)
- exitplan-review は既存 `test_cursor_runs_print_mode_read_only_with_plan_in_prompt` が
  同じ契約を固定済み

## 0.4.0

**コードフェンス付き REVIEW_CLEAN の誤 block 修正 + hook 共通ヘルパー `hooks/_common/`
新設 + 外部 CLI の process group 停止 + CHANGELOG 新設** (2026-08 精査バックログ
を 1 batch で対応)。

### 1. REVIEW_CLEAN 判定の修正 (誤 block)

`is_clean_review` は「非空行が 1 行だけ」を要求していたが、prompts 自体が sentinel を
コードフェンス内で提示していたため LLM はそれを写し、

    critical 指摘はない
    ```
    REVIEW_CLEAN
    ```

という実出力 (2026-08-20 の Stop hook) が指摘扱いになって `decision: block` が出ていた。
exitplan-review ではこの誤 block が `EXTERNAL_AI_REVIEW_MAX` の枠も消費する。

- **判定を `hooks/_common/sentinel.py` に集約**し、次の規則に変更:
  1. コードフェンス行 (``` / ~~~、言語指定付き含む)・装飾だけの行 (`---` / `***` 等)・
     空行を除く
  2. 残りがすべて sentinel 行 (`` ` `` / `*` / `#` / 括弧 / 句読点を除いて `REVIEW_CLEAN`)
     なら clean
  3. 残りが「sentinel 1 行 + もう 1 行」で、その 1 行が **「指摘なし」を述べる短い 1 文**
     (箇条書き / パス / 行参照 / 強調 / インラインコード / 逆接を含まず 80 文字以下で、
     「指摘はない」「No critical issues」等の否定文で文が終わる) なら clean
  4. それ以外 (sentinel + 指摘本文、指摘のみ、3 行以上) は従来どおり clean ではない
- **判断**: 前置き 1 文を許容するかは安全側との trade-off。許容しないと実出力相当が
  block され続けるため許容するが、行全体が否定文の allow-list に **完全一致** し、指摘本文
  の兆候が無い行だけに限定した。「問題ない箇所もあるが X は壊れる」のように否定の後に
  本文が続く行、「認可チェックが抜けている点以外は問題なし」「Missing null check;
  otherwise no issues」のように本文の後ろに否定文が付く行 (L2 レビューで見つかった
  search + 末尾アンカーの穴)、"No critical issues, but ..." のような逆接、`src/app.py:12`
  などのパス参照、文の区切り (`。` `;` `,`) を含む行は前置きとして認めない。
  sentinel を含まないフェンス / 罫線だけの出力も指摘扱い。誤 block は「指摘なしの本文を
  Claude が読んで無視する」1 ターンの損失で済むが、誤 clean は critical feedback を
  silently drop するため、迷ったら clean にしない
- **prompts** (`planning-cursor.md` / `planning-codex.md` / `post-implementation-cursor.md`):
  sentinel をフェンス無しの 1 行として提示し、「コードフェンスで囲まない」を明記
- cursor の `--output-format json` 採用は見送り (sentinel 判定で吸収でき、出力契約を
  増やさない。必要になれば別 issue)

### 2. hook 共通ヘルパー `hooks/_common/` の新設

3 hook で同型だった処理を `hooks/_common/` に集約し、各 hook の `__main__.py` 冒頭で
`hooks/` を `sys.path` に載せて参照する。`__file__` 相対の plugin root 内配置なので、
`${CLAUDE_PLUGIN_ROOT}` が `~/.claude/plugins/cache/` のコピーを指していても解決する
(`_common/tests/test_bootstrap.py` が plugin root をコピーして各 hook を起動し、これを固定)。

| module | 置き換えた重複 |
|---|---|
| `sentinel.py` | `is_clean_review` ×2 (exitplan-review / post-implementation-review) |
| `subproc.py` | `subprocess.run` ラッパ ×3 (cursor ×2 / codex)、`is_available` の `shutil.which` ×4 |
| `cursorcli.py` | cursor agent の存在確認と review 用 argv (`--trust --print --mode plan`) |
| `flock.py` | flock 付き read-modify-write (exitplan マーカー / post-implementation 状態ファイル) |
| `hooklog.py` | `[<hook>] msg` の stderr ログ ×3 |

- 共通化しないもの: hook 固有の状態機械と、review 中ずっと保持する非ブロッキングの
  `cursor_lock` (ロックファイルを開けない環境で直列化を諦める fail-open 分岐が固有)
- `run_reviewers` の `overall_timeout` を除去。各レビュアーが自前の `TIMEOUT_SEC` で必ず
  返り、`ThreadPoolExecutor` の with 終端が全 future を待つため、`as_completed` の
  timeout は実質効いていなかった (dead logic)
- README の設計原則 5 (「hook 間の共通ヘルパーなし」) を現状に合わせて更新

### 3. 外部 CLI の timeout 時に process group ごと停止

cursor / codex の起動を `subprocess.run(capture_output=True, timeout=…)` から
`_common.subproc.run_captured` (`Popen(start_new_session=True)` + `communicate(timeout)` +
`os.killpg(SIGTERM)` → 猶予 5s → `os.killpg(SIGKILL)` + 残出力の読み捨て) に置き換えた。

- **再現結果 (confidence=medium のため着手前に実測)**: チケットの「孫が stdout を握ると
  hook が harness timeout まで停止する」は **Python 3.8+ では再現しない**。現行 `run()`
  は POSIX では timeout 後に `kill()` + `wait()` だけを行い `communicate()` を呼ばない
  (3.9.6 / 3.14.0 で 1.00s で返ることを確認)。旧 `run()` (≤3.7) 相当の経路でのみ 30s
  ハングした。実害は「stdout を継承した孫が取り残されて走り続ける」リソースリーク
  (cursor-agent / codex の課金・CPU) で、本修正の位置づけは **孫プロセスのリーク防止**
- 新ヘルパー自身は kill 後に `communicate()` で読み捨てるため、SIGTERM を無視する孫が
  いても無期限待ちにならないよう 2 段 (TERM → 猶予 → KILL) にし、それでも EOF が来ない
  (グループを抜けた孫が pipe を握る) 場合は read 端を閉じて直接の子だけ回収する
- `run_captured` が起動した子 (pgid == pid を保証) には `killpg(pid)` でグループ全体に送る。
  リーダーが未 reap の間は pid が再利用されないので常に安全で、リーダーが既に zombie
  (cursor-agent 本体が落ちて helper だけが pipe を握るケース) でもグループに届く。
  `getpgid` でリーダー確認してから送る案は、macOS が zombie に ESRCH を返して
  `send_signal` → 内部 `poll()` が reap → signal 不達 → 孫が残る経路になるため不採用
  (L2 レビューで実測)。reap 済みの場合はグループにメンバーが残っている限り pgid 番号が
  再割当てされないことを利用し、`killpg(pgid, 0)` で存在確認してから送る (空なら送らない)。
  外部で作った Popen に対してだけ `getpgid` でリーダーかを判定し、リーダーでなければ直接の
  子のみに送る。hook 自身の process group に signal が飛ぶ経路は無い
- 「止まった」の判定は pipe の EOF ではなく **process group に生きたメンバーが居ないこと**
  で行う (Codex PR レビュー P2)。リーダーが死んで EOF が来ても、SIGTERM を無視して出力を
  /dev/null に向けたメンバー (`trap '' TERM; sleep >/dev/null &`) は残りうるため、猶予内に
  居なくならなければ SIGKILL を送る。全員が TERM で死ぬ通常ケースは probe で即座に返る。
  CLI が正常終了した後も同じ probe で残存メンバーを確認し、居れば同じ手順で止める
  (結果は捨てない)
- 生死判定は `killpg(pgid, 0)` の存在確認に加えて **zombie を除外** する (Codex R2 P2)。
  PID 1 が孤児を reap しない Linux コンテナでは、メンバー全員が死んでも zombie として
  グループに残り `killpg(pgid, 0)` が成功し続けるため、存在確認だけでは停止ごとに猶予 2 回分
  (本番定数で 10 秒) を待ってしまう。Linux では `/proc/<pid>/stat` (state が `Z` 以外かつ
  pgrp 一致)、`/proc` が無ければ `ps -A -o pid=,pgid=,stat=` (POSIX。`ps -g` は procps で
  session 選択になるため不使用) で数え、zombie だけなら即座に停止扱い。どちらも使えない
  ときは SIGKILL 送信後 `KILL_SETTLE_UNKNOWN_SEC` (0.5s) で待機を打ち切る。最悪所要時間
  (timeout + 3 × KILL_GRACE_SEC) は変わらない
- kill 猶予 (最悪 3 × 5s) を hook timeout に織り込むため、hooks.json の Stop timeout を
  660 → **690** に変更 (cursor 600 + 猶予 15 + git 49 = 664 が 660 を超えていた)。
  Stop / ExitPlanMode の予算式をテストで固定
- stdin は `input_text` が無ければ `/dev/null` (hook 自身の stdin = payload の pipe を
  子に継承させない)。出力は `errors="replace"` でデコードし、非 UTF-8 出力で例外にしない
- explore-parallel のバックグラウンド起動 (`os.kill(pid, SIGTERM)` でリーダーのみ停止)
  は (残骸 GC / PID 再利用対策) と合わせて扱うため本リリースでは変更していない

### 4. exitplan-review のマーカー読み取りバグ修正 (新規テストで発見)

`release_slot` が hash を空にすると本文は `"\n<count>"` になるが、読み取り側が全体を
`strip()` してから分割していたため `hash=<count>` / `count=0` と誤読し、枠を 1 つ戻した
だけで上限カウントがリセットされていた (block → 別プラン clean → 以降 1 回多く block
できる)。行単位で読むよう修正。

### 5. CHANGELOG 新設 / docs

- `CHANGELOG.md` を新設し 0.1.0 → 0.3.1 を git log から起こした。撤廃済み環境変数
  `EXTERNAL_AI_POST_REVIEW_MAX` と互換挙動は 0.3.0 の Deprecated 節に記載
- README: 前提を Python 3.11+ に統一、設計原則 5 を更新、環境変数表の参照先を CHANGELOG
  に、ファイル構成に `CHANGELOG.md` / `hooks/_common/` / `exitplan-review/tests/` を追加
  (存在しない `CLAUDE.md` の行を削除)

### テスト

累計 **177 件** (post-implementation-review 98 → 101、exitplan-review 26 新設、
`_common` 50 新設)。全て cursor / codex を起動せず、モックか PATH 先頭の偽 CLI
(bash script) で検証する。

- `_common/tests/test_sentinel.py`: 素の sentinel / フェンス・装飾 / フェンスや罫線だけの
  出力は非 clean / 許容する前置き 20 種 / 拒否する 1 行 28 種 (本文 → 否定文の鏡像を含む) /
  sentinel + 指摘 / 文中埋め込み
- `_common/tests/test_subproc.py`: 孫が stdout を握る timeout で猶予込みの上限内に返り
  孫が死ぬ / 親子とも SIGTERM 無視 → SIGKILL / リーダーが先に exit (zombie) / リーダーは
  TERM で死に孫だけ TERM 無視 / pipe を握らず TERM を無視するメンバーが猶予後に SIGKILL
  される (リーダーが TERM で死ぬ型・リーダーも TERM 無視の型) / 全員 TERM で死ぬ通常ケースは
  猶予を待たない / 正常終了後に残った background メンバーを止める (残存なしなら遅延しない) /
  zombie だけのグループは待たずに settle・live が残れば SIGKILL 昇格・判定不能なら
  SIGKILL 後に短い上限で打ち切り (probe を mock) / `_group_state` の分類・`/proc/<pid>/stat`
  パーサ・実機 probe / stdin 入力あり / hook 自身の process group に届かない / リーダーで
  ない子には killpg しない / reap 済みでグループも空なら送らない / 出力契約 (非 0・空・
  非 UTF-8・コマンド不在)。孫の死亡判定は zombie も死亡扱い (PID 1 が reap しない環境対応)
- `_common/tests/test_flock.py`: RMW の往復 / truncate / 例外後の解放 / 8 スレッド直列化
- `_common/tests/test_bootstrap.py`: plugin root をコピーして 6 経路の hook を起動し
  import エラーが無い / `hooks/` 直下に `.py` や import 可能な名前のディレクトリが無い
- `exitplan-review/tests/test_sentinel_flow.py`: 実出力相当の clean で block せず枠が戻る /
  指摘で block・マーカー消費・参照コピー / 片方 clean 片方指摘 / 両方失敗 fail-open /
  例外 / 同一 hash skip / 上限 / release 後の上限維持 / 早期 return 群
- `exitplan-review/tests/test_cli_timeout.py`: 偽 cursor / codex の timeout で孫が死ぬ /
  argv (`--print --mode plan` / `exec -s read-only --ephemeral`) と stdin / 非 0 / 空 /
  切り詰め / CLI 不在 / レビュアー timeout + kill 猶予が ExitPlanMode の hook timeout に収まる
- `post-implementation-review/tests`: フェンス付き clean で block せずレビュー済みに確定 /
  sentinel + 指摘は block (`TestFencedCleanSentinel`)、`TestIsCleanReview` に配線確認を追加、
  Stop の予算式に kill 猶予を反映

## 0.3.1 (2026-08-17, dac1957)

**入れ子 git repo の混入と bashsnap 孤児を修正**。0.3.0 を実環境に投入した直後の
state ファイルから発見。

1. **入れ子 git repo が pending に混入する** — `git status --porcelain -uall` は入れ子の
   git リポジトリを展開せず `dir/` のまま返す (`-uall` なら常に個別ファイルになるという
   前提が誤り)。中身は別リポジトリの変更なのでレビュー対象にしてはならない。実害は
   「空 diff → 破棄」で出ていなかったが、毎ターン pending を汚し無駄な git 呼び出しを
   生んでいた。`status_snapshot` で末尾 `/` のエントリを捨て (根本原因)、`_resolve_paths`
   でもディレクトリを弾く (0.3.0 が state に書いたエントリへの防御)
2. **bashsnap の孤児が 48 時間残る** — PreToolUse だけが走り Bash が実行されなかった場合
   (permission 拒否 / 別 hook の block / 中断) は PostToolUse が来ずスナップショットが
   孤児になる。`BASH_SNAPSHOT_TTL_SEC = 3600` を新設し GC でディレクトリ別に TTL を当てる

テスト 98 件 (回帰 5 件追加。入れ子 repo を実際に `git init` して `dir/` が返る前提自体も
assert)。

## 0.3.0 (2026-08-16, ae57f87 + 547ba0d)

**post-implementation-review をターンスコープ化**。Stop hook のレビュー対象を
「前回 Stop がレビュー対象として消費した時点以降に、このセッションが変更したファイル」に
限定した。従来は作業ツリー全体の `git diff HEAD` を投げていたため、同一ディレクトリで
2 セッションが動くと一行も編集していないセッションが隣の編集を 5〜10 分かけてレビューし、
cursor agent が同一プロジェクトで並走して失敗していた (実測 2026-08-14)。

1. `PostToolUse(Write/Edit/NotebookEdit/Bash)` で変更パスを session_id キーの `pending`
   に記録。`PreToolUse(Bash)` + `PostToolUse(Bash)` の `git status` スナップショット比較で
   `sed -i` 等の Bash 経由の変更も属性付きで拾う (`EXTERNAL_AI_POST_REVIEW_BASH_TRACKING`
   で無効化可)
2. `Stop` で `pending` を flock 下で `in-flight` へ原子的に予約 (drain-at-Stop)。割り込みで
   hook が kill されても TTL 超過分を後続 Stop が回収する
3. 復元は片側だけ: cursor 失敗 → pending に戻す / REVIEW_CLEAN・block → レビュー済みとして
   確定 (パス単位の HEAD 基準 diff hash を記録し、同じ差分を再レビューしない)
4. cwd キーの flock で cursor agent を直列化。`IN_FLIGHT_TTL_SEC = cursor.TIMEOUT_SEC + 300`
   (下回ると走行中の in-flight を横取りするため cursor 側 timeout から導出)
5. 状態ファイルの 48 時間 TTL GC を追加 (0.2.0 以前の `$TMPDIR/post-review-markers/` と
   `post-review-*.txt` の残骸も掃除)
6. 新しい無効化スイッチ `EXTERNAL_AI_POST_REVIEW=0`
7. **内部 git timeout を hook timeout 内に収める** (547ba0d, version 据え置き) —
   rev-parse 2s / status 5s / ls-files 10s / パス単位 diff 5s に再設定し、
   `_collect_diffs` に経過時間予算 `COLLECT_BUDGET_SEC=30` を追加 (超過分は deferred
   として pending に戻す)。hooks.json の timeout と内部 timeout の整合をテストで固定

### Deprecated

- **`EXTERNAL_AI_POST_REVIEW_MAX` を撤廃**。0.2.0 ではセッション単位のレビュー回数予算
  (`DEFAULT_MAX_REVIEWS = 2`) だったが、block 後の Stop は `stop_hook_active=true` で来る
  ため同一ターン内の再レビューは発生せず、事実上「ターンをまたいだ回数制限」としてしか
  効いておらず、長いセッションでは 3 ターン目以降レビューが黙って止まっていた。
  ターンスコープ化で不要になったため撤廃
- **互換挙動**: `EXTERNAL_AI_POST_REVIEW_MAX=0` を無効化スイッチとして使っていた環境の
  ため、`EXTERNAL_AI_POST_REVIEW` 未設定かつ `MAX=0` のときだけ無効化として解釈する。
  `0` 以外の値は無視される (回数制限は掛からない)。新しい正規のスイッチは
  `EXTERNAL_AI_POST_REVIEW=0`

テスト 89 件を新設 (受け入れ基準 11 項目、`post-implementation-review/tests/`)。

## 0.2.0 (2026-04-21, af82155 + d1443d5 + ce17aff)

**Cursor + Codex クロスレビュー + Stop hook 差分レビューを追加**。

1. `exitplan-review-codex` を `exitplan-review` にリネームし、Cursor (既存コードベース整合) +
   Codex (要件 / アーキ) の並列クロスレビューに再編 (`ThreadPoolExecutor`)
2. `post-implementation-review` を Stop hook として新設 (`git diff HEAD` + untracked を
   Cursor で差分レビュー)
3. プロンプトを `prompts/*.md` に外部化し、タイミング別の担当観点を明示
4. `EXTERNAL_AI_REVIEW_MAX` / `EXTERNAL_AI_POST_REVIEW_MAX` で無効化・回数制御
5. Codex セルフレビュー指摘への対応: `REVIEW_CLEAN` sentinel で「指摘なし」を検出し無用な
   block を回避 / `cursor agent --mode plan` で読み取り専用化 (`--trust` は workspace 信頼用) /
   外部 CLI の returncode != 0 を失敗扱い / fcntl.flock による原子的スロット取得 /
   plan・diff のハッシュを切り詰め前の全体で計算
6. **Codex PR レビュー指摘 R1-R6 対応** (d1443d5 / ce17aff, 同日・version 据え置き):
   - R1/R2: REVIEW_CLEAN や reviewer 失敗でクォータを消費しない (block 確定時のみ消費)
   - R3: 初回コミット前 repo では `git diff --cached` にフォールバック、worktree 外は素通り
   - R4: 51 番目以降の untracked 変更が重複判定に反映されない問題を修正
   - R5: `is_clean_review` を「非空行が 1 行のみで、その行が REVIEW_CLEAN」の厳密判定に
     (REVIEW_CLEAN + 後続指摘の混在で block がスキップされない)
   - R6: 並行実行で max を超えた block を許す問題を `reserve_slot` + `release_slot` で修正

後続 (version 据え置き): 個人環境パスの除去 (7e8ba2c, 2026-04-21)、実装者向け
`CLAUDE.md` の撤去 (767ade2, 2026-05-09。設計判断は README / hook 別 CLAUDE.md /
commit log に残す方針)。

## 0.1.0 (2026-04-12, 38e07e3)

初版。`explore-parallel` (Explore サブエージェント起動時に Cursor Agent を並走させ
`additionalContext` で注入) と `exitplan-review-codex` (ExitPlanMode 時に Codex で
プランレビューし最大 2 回 `decision: block`) の 2 hook。
