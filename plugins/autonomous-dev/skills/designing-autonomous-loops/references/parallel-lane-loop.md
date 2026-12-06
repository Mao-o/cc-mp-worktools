# 並列レーン型ループ (brain + worktree サブエージェント)

1 つの main セッション (brain) が、worktree に隔離したサブエージェント (レーン) を並列に走らせ、機械ゲート → 隔離レビュー → CI → main 統合までを自走させる型。issue 消化型のループ (SKILL.md §4) を、直列の 1 本から並列の N 本に広げたもの。

目次: 使い所 / 役割 / レーンの状態遷移 / 設計の手順 / 統合経路の選び方 / ゲート / brain の context 予算 / 速さ (律速・上限・起票) / 罠 (実測) / 実例

## 使い所

次のすべてを満たすときに選ぶ。どれかが欠けるなら、直列の issue 消化型のほうが安い。

- backlog に、互いに独立に進められる単位がある
- その単位を、**ファイルが重ならないレーン**に切れる
- 1 件の実装に 10〜60 分かかる (並列の効果が出る規模)
- 実装の正しさを、終了コードで判定できる機械ゲートで確かめられる

## 役割

| 役 | 起動 | やること | やらないこと |
|---|---|---|---|
| brain | main セッション (`/loop`) | dispatch・ゲート・統合・記録・loop.md の改訂 | product コードを書くこと。例外は、レビューが形まで確定させた数行の修正だけ |
| L1 | Agent, `isolation: "worktree"`, name なし | 1 レーンの実装、commit まで | push・PR 作成・tracker の操作・他の worktree への書き込み |
| reviewer | Agent, isolation なし, 上位モデル | L1 の worktree を read-only でレビューし、指摘を形まで出す | ファイルの変更 |
| fix | Agent, isolation なし, worktree の絶対パスを渡す | 指摘への対応と commit | 指摘の範囲外の変更 |
| audit | Agent, isolation なし, read-only | テスト精査の候補出し (`test-audit.md`) | ファイルの変更 |

## レーンの状態遷移

```mermaid
stateDiagram-v2
    [*] --> dispatched: claim + brief
    dispatched --> l1_done: L1 報告
    l1_done --> gate: 機械ゲート
    gate --> fix: FAIL
    fix --> gate: commit
    gate --> review: PASS
    review --> fix: 判断が要る指摘
    review --> gate: brain が確定修正
    review --> ci: 指摘なし
    ci --> fix: FAIL
    ci --> merged: green → 統合
    dispatched --> escalated: 中断条件
    merged --> [*]
    escalated --> [*]
```

遷移ごとに、append-only のイベントログへ 1 行を書く。ログの設計は `self-tuning.md` にある。

## 設計の手順 (新しいプロジェクトに入れるとき)

1. **リスク台帳を作る** (SKILL.md §6)。並列化しても、外向き操作の種類は変わらない
2. **レーンの切り方を決める**:
   - 過去の競合を見て、ファイルが重ならない単位を選ぶ。plugin・package・サービスなどのディレクトリ単位が典型
   - 全レーンが触る共有ファイル (root の manifest・README・CI 設定) は、**排他レーン**に寄せる
   - 共有ファイルを触らざるを得ない例外 (manifest の自 entry だけの同期など) は、許す条件を機械ゲートで判定する
3. **統合経路を決める** (下の表)。外向きの操作なので、ユーザーに確認する
4. **機械ゲートを作り、負の例で smoke してから使う** (下の「ゲート」)
5. **brief を自己完結で書く**。L1・reviewer・fix のそれぞれについて、禁止事項 (理由つき)、完了条件、中断条件、報告の形式、提案の欄を入れる。brief は tracker やループのファイルが無い worktree から読まれるので、絶対パスで渡す
6. **制御スクリプトを用意する**: [`scripts/loopctl.py`](../scripts/loopctl.py) をコピーし、プロジェクト固有の部分 (docstring の冒頭に列挙。workflow 名・branch の接頭辞・統合後の検査・排他の取り方など) を書き換える。統合は `--dry-run` で検証する。cleanup は event の `wt=` で記録したレーンの worktree だけを消す。worktree のパスが分かった時点 (dispatch か L1 の報告) で `loopctl.py event <lane> <種別> wt=<絶対パス>` を記録する
7. **loop.md を書く**:
   - 毎 tick の手順と停止条件
   - パラメータ表 (可変)
   - 不変の節 (リスク・Git・ゲート・削除ゲート・権限)
   - 25,000 byte で切られるので、本文は 16KB 程度に抑え、brief や手順の詳細は別ファイルにする
8. **改変検出の基準を取る** (`loopctl.py docs-snapshot`)。最初の 2〜3 tick は同席する

## 統合経路の選び方

| 条件 | 経路 | 代償 |
|---|---|---|
| 外部レビュー bot の往復を merge 条件にする | PR → bot 往復 → merge (直列の merge slot) | bot が収束しないと止まる。PR ごとに往復のコストがかかる |
| bot を使わず、main を常に green に保つ | レーン branch を push し、CI を手動起動 (`workflow_dispatch`) → green の SHA だけを一時 worktree で merge → push | レーンあたり CI 1 回分の待ちが増える (他レーンと並走すれば吸収できる) |
| 最速。main が数分赤くなってもよい | 一時 worktree で merge → push → 事後の CI。赤なら stop-the-line | 壊れた版が数分配布されうる |
| bot も branch CI も待たず、まとめて検査してから出す。main を手元の作業 worktree (dogfood) が checkout している | レーンはローカル専用の統合ブランチ (例: `loop/stage`) にだけ merge → まとまったら統合後の head に全体検査 → 通った head だけを main へ push | 公開がまとまって遅れる。検査中の merge の扱いを tool で塞ぐ必要がある (下記) |

選ぶ前に、次の 3 点を確かめる:

- **PR を作るだけで bot の自動レビューが走るか**: 走るなら、bot を使わない経路で PR を作ると、利用枠を浪費し、誰も読まないコメントが溜まる
- **リリース (tag・publish) がどのイベントに紐づくか**: main への push だけで打たれるのか
- **branch protection の有無**: 直接 push が通るか

統合の作法:

- **shared checkout では merge しない**: shared checkout はユーザーの別作業の branch にいることがある。`git worktree add --detach <tmp> origin/main` で一時 worktree を作って merge し、`push origin HEAD:main` する
- **統合するのは CI green の SHA だけ**: 制御スクリプトの側で、green でない SHA を拒否する
- **merge 後に main が進んでいたら**、merge 結果に対してレーン範囲の検査をやり直してから push する
- **他セッションとの直列化**: merge slot などの排他を取る

ローカル統合ブランチ + 一括公開の作法:

- **main を直接触らない理由を確かめる**: 手元の plugin やツールが main の worktree から
  直接読まれる構成だと、検査前のコードを main に入れた瞬間に手元の動作が変わる
- **検査する commit を先に固定し、その commit だけを push する**: 全体検査に数分かかる間に
  別の tick が統合ブランチへ merge すると、「検査後の HEAD を push」では検査していない
  merge まで出る。`git push origin <検査した sha>:refs/heads/main` と明示する
- **検査中は統合ブランチへの merge を止める**: 公開側がロックを持ち、統合側はロックが
  持たれていれば「次の tick で再試行」の終了コードで返す。loop.md の文で禁じるだけだと、
  background で回した公開と次の tick が普通に重なる
- **ロックは OS が持つもの (`fcntl.flock` など) にする**: process が終われば kill でも外れる
  (ロックの fd を子 process に継がせないときに限る。Python の `os.open` は既定で継がないが、
  shell の `exec 9>merge.lock` は継ぐので、background に残った子が持ち続け、親を kill しても外れない)。
  pid を書いたファイルでは、空や壊れたファイル・別の process に再利用された pid が残ると
  再試行が永久に続き、死んだ pid を 2 つが同時に取り直すと両方が持てる。flock のファイルは
  解放しても消さない (消すと、消す前に開いた側と作り直した側が別のファイルに flock を取る)。
  BUSY が続くときの持ち主は `lsof <merge.lock のパス>` で分かる (書き込みで開いたロックも、読み取りで開き直したロックも、
  持ち主の pid が出る)。持ち主が終わるのを待ち、ファイルは消さない (持たれている間に消すと、2 つの integrate が同時に持てる)
- **検査も git も期限を付ける**: ロックを持ったまま流すもの (git の fetch / push / merge、検査の unittest と script) のどれかが
  終わらないと、ロックが外れず、以後の integrate が BUSY を返し続ける。外部コマンドには期限を付け、過ぎたら子の process group ごと止めて
  失敗で終える (ロックは終了で外れる)。ひな形の `loopctl.py` は git 1 回あたり 300 秒 (`GIT_TIMEOUT`)、検査 1 本あたり 1800 秒
  (`CHECK_TIMEOUT`)。検査は suite の最長に余裕を足した値に直す。main への push が期限を過ぎたときは届いたか分からないので、
  再試行せず exit 5 で終え、次の tick が origin/main を見直す
- **未公開かどうかは git で判定する**: 「最後の公開イベント以降の merge」とイベントの
  順序で数えると、検査中に入った merge が次の一覧から落ちる。merge の SHA が公開済みの
  main に含まれるか (`merge-base --is-ancestor`) で判定する
- **未公開の merge がある単位 (plugin) には dispatch しない**: レーンの worktree は
  origin/main から切られるので未公開の変更を土台にできず、version も 1 回の公開の中で
  2 回 bump してしまう (tag の job が最新の version しか打たない repo では、途中の版の
  tag が欠ける)。止まった単位があることを、公開を急ぐ条件の 1 つにする
- **公開のきっかけはパラメータにする**: 未公開の件数・最古の未公開からの経過時間・
  止まっている単位の有無・停止の直前

## ゲート

- **判定は終了コードで行う**: 出力を `| grep` に繋ぐと、終了コードが grep のものに置き換わり、FAIL を素通りする
- **検査の種類**:
  - shared checkout のレーン範囲内に来歴不明の差分が無いこと (L1 の書き漏れの検出)
  - 範囲の逸脱が無いこと
  - version の bump と CHANGELOG
  - テスト
  - manifest の validate (warning も FAIL にする)
  - lint (CI と同じ版)
  - 宣言している下限の runtime で構文が通ること
  - 公開物の衛生 (内部トラッカーの ID・個人パスが追加行に無いこと)
- **検査を足したら、負の例を流して本当に落ちることを確かめる**: 実測では、lint の検査が version manager の shim の失敗で常に FAIL になっていたのを、smoke で見つけた。空のチェックも常に落ちるチェックも、負の例を流さないと気付かない
- **fix の後のレビューを tool に任せきらない**: 体数を決める tool は「レビュー済み」を返しても、fix が判定のロジックを足した・変えたなら、fix の差分に絞った adversarial を 1 体立てる。実測では、高リスクのレーンの fix 後の再レビューが 4 回中 3 回、旧版で検査していた形の素通し (fail-open) を見つけた。どれも fix をした agent 自身の旧新比較から漏れていた
- **「緩める処理」を足す fix は往復に上限を置く**: 素通しを直す fix が別の緩める処理を足し、その処理が新しい素通しを作る、が続いた (1 レーンで fix 3 往復・約 10 時間)。緩める処理の再レビューで素通しが 2 回続いたら、3 回目は処理を取り除いて閉じる (締めすぎは仕様として記録する) か、人に回す
- **旧新比較の入力の形を brief に書き足し続けない**: 後段のレビューが見つけた「比較に無かった形」を毎回 brief に足すと、brief が膨らみ (28KB)、次の抜けはまた別の形で来る。入力の原子のライブラリと旧新・実シェルの比較を共通ツールにし、抜けはツールの原子として足す
- **ゲートはループの不変領域に置く**: 検査の追加はよいが、削除・緩和はユーザーの承認を要する。brain が自分の仕事を楽にするためにゲートを緩める経路を、構造的に塞ぐため

## brain の context 予算

- **読むものは定型の報告だけ**: 報告は番号つきの定型項目にする。brain は diff 本体やログの全文を読まない
- **状態はセッションの記憶に置かない**: イベントログ・tracker・git に置き、毎 tick の冒頭に実物から再構成する。compaction や二重起動があっても、同じ結論になる
- **ペーシング**: レーンが走っている間は、長い保険の wakeup (例: 1800 秒) を置く。background の完了通知が先に起こすので、待つための短い wakeup を積まない。完了通知と予約済みの wakeup の相互作用は公式 docs に記載が無いので、tick を冪等に作って吸収する

## 速さ (律速・上限・起票)

測り方 (スリープを除く・閉じたチケット/h・run の窓) は `self-tuning.md` の「計測」にある。

- **律速は単位ごとの直列になりやすい**: レーンを単位 (plugin など) で切ると、同じ単位のレーンは 1 本ずつになる。占有が 9 割を超える単位が、run の長さを決める。lane_cap を増やしても縮まない
- **同じ単位に 2 本目を許す条件**:
  - 次の 3 つを全部満たすときだけ許す
    - (a) チケットの本文から見て、触るファイルが重ならない見込み。2 本目の L1 には、1 本目のファイルを避けるよう渡す
    - (b) 2 本とも判定 (ガードの読みなど) を変える変更ではない。組み合わせはどちらのレビューにも入らない
    - (c) 排他のレーンではない
  - version や CHANGELOG のように必ずぶつかる行は、ゲートの前に統合ブランチを取り込み、先に入った版の上に段 (patch / minor) を上げ直す道具で機械的に解く。それ以外の衝突は fix agent に回す
  - 実測 (1 run): 並走は時間の 40〜50%。機械で解けた衝突が 7 回、人手が 1 回、並走が原因の手戻りが 2 件
- **run の上限の手前で補充を控えさせない** (2026-11-27 に入れた手順。未評価):
  - brain は「走っている分が通れば上限に届く」と見て、新しいレーンを起こさなくなる。12 h の予算のうち 5.3 h で止まり、最後の 2.1 h は 1 本だった
  - 補充は枠と選択の規則だけで決める
  - 上限に届いたら、gate を通ったレーンは統合する。途中のレーンは agent を止め、途中成果を ref に残す。tracker の note に工程と ref を書いて claim を外し、次の run に持ち越す
  - agent を止める手順 (TaskStop → 止まったことを ListAgents で確かめる) は、まだ一度も使っていない
- **起票の段にも脅威モデルを効かせる** (2026-11-27 に入れた規則。未評価):
  - レビューの brief に「範囲外に回す」と書いても、brain が範囲外の指摘をそのまま起票すると、ガードのチケットはレーン自身の報告から増え続ける (ある run でできた 9 件がすべてレーンの報告からで、うち 7 件は普段書かない形。close は 3 件)
  - 普段書かない形は、候補としてファイルに 1 行残す。5 件たまったら、README にまとめるチケットを 1 件だけ起票する。迷ったら起票する
- **人の判断の回答をループに戻すとき** (2026-11-27 の反映で気づいた点):
  - 優先度を回答に合わせる。ループが拾わない優先度のまま残さない
  - 回答に含まれる打ち切りの分岐を、チケットの note に書く
  - 「閉じずに残す」分岐は、依存か優先度で選択の一覧から外す
  - 確かめは、ラベルの一覧ではなく選択のクエリそのもので行う

## 罠 (実測)

**worktree・隔離**

- **gitignore 済みのディレクトリは、サブエージェントの worktree に存在しない**: `.claude/` が gitignore されていると、brief もループのファイルもそこには無い。絶対パスで渡す
- **`isolation: worktree` の切り出し元**: 既定では remote の default branch のキャッシュから切る (`worktree.baseRef`)。shared checkout の未 push commit は見えない。fetch が古いと、古い main から切る。tick の冒頭で fetch する
- **fix・review の agent に `isolation: worktree` を付けない**: 新しい worktree が割り当てられ、直すべきコードがそこに無い。isolation なしで起動し、絶対パスを渡す
- **停止した isolation L1 を SendMessage で再開しない**: 再開した agent が worktree を失い、別のレーンに書き込んだ実例がある。fresh な L1 を立て直し、途中の成果は patch で渡す

**サブエージェントの起動と道具**

- **agent teams が有効だと、name 付きの Agent 呼び出しは teammate になり、結果が返らない**: レーンの agent には name を付けない
- **background のサブエージェントは道具が限られる**: Agent・Skill・AskUserQuestion・ScheduleWakeup を持たない。L2 への fan-out や skill の起動を前提にしない。スクリプトは絶対パスで Bash から実行させる
- **background のサブエージェントの permission prompt は、main に表示される**: 初回の同席で「常に許可」を溜めておく。許可が足りないと、無人のときにエラーも出さずに止まる
- **相談ツール (advisor など) をレーンに使わせない**: 相談中に stall した実例が複数ある
- **background 処理を残したまま「完了」を通知したサブエージェントは、自分では再開しないことがある**: 処理が終わっても止まったままで、SendMessage で起こすまで進まなかった (約 80 分)。「完了通知なのに定型の報告が無い」を異常として扱い、worktree の HEAD と処理の生死を見て、必要なら起こす。status に「報告待ちのまま N 分」を出す
- **マシンのスリープで実行中のサブエージェントが API error で落ちる**: 通知は来るので、SendMessage で再開できた (worktree は残っていた)。上の「SendMessage で再開しない」の実例があるので、再開の指示には「最初に worktree の git status / diff を見て、自分の編集だけが載っているか確かめる」を必ず入れる

**実測 (サブエージェントが実シェルで挙動を確かめるとき)**

- **「偽物を PATH の先頭に置け」だけでは本物の CLI を防げない**: 1 run で sudo・kubectl (約 20 回)・aws・gh pr create が本物で走った。すり抜け方が毎回違う: 入力の絶対パスのコマンド語、片方のシェル専用の関数定義、比較元から引き継いだパス、heredoc で書いたデータの中の `EOF` 行で heredoc が切れて残りが作業シェルで実行される
- **実測の作業シェル自体を閉じ込める**: PATH を `<偽物>:/usr/bin:/bin` に限り、cwd を一時ディレクトリに固定し、bash と zsh で `command -v` が偽物を指すことを先に assert する。cwd を渡し忘れると、fuzz の入力 (`cat >f`) が shared checkout に書く
- **シェルのコードを含むデータは heredoc で書かせない**: Write ツールでファイルにする
- **これらを brief の文章だけで守らせない**: 決定的に防げるものなので、実測用の実行ラッパーを tools に置く (または hook で弾く)。文章のルールは毎回別の形ですり抜けられる

**共有リソース**

- **`git stash` は worktree 間で共有される**: `refs/stash` は common dir にある。並行レーンの変更を巻き込む
- **scratchpad も並行レーンで共有される**: 一時ファイルの名前にレーン名を入れる
- **`cd <shared> && git ...` は shared checkout を汚す**: git は `git -C <path>` で打つ
- **別セッションが、未 push の branch を「孤児の保全」として PR 化することがある**: 経過時間では、作業の終了を判定できない。判定するなら worktree の `git status` を見る

**レポジトリと CI**

- **`gh pr merge --delete-branch` の非 0 終了を「未 merge」と読まない**: branch がレーンの
  worktree で checkout されていると、merge は成功した後でローカル branch の削除だけが
  失敗する。制御スクリプトは終了コードではなく、`gh pr view --json state,mergeCommit` の
  結果で merge の成否を判定し、記録する (終了コードで die すると、merge 済みなのに記録が
  残らず、再試行は「OPEN ではない」で落ちる)
- **他レーン・ループ外の作業 (open PR・他人の claim) と同じ単位には dispatch しない**: semantic な衝突は、merge-tree では検出できない。open PR の一覧は、毎 tick の再構成で取得する
- **制御スクリプトの中の `git push` や gh は、PreToolUse hook から見えない**: アカウント検証などの hook が働かないので、スクリプトの側で同等の検査 (gh の active account と repo owner の一致など) をしてから実行する。brain やレーンが Bash から直接打つ git (`git -C <wt> commit` など) は、hook を通る
- **squash は merge-base を基点にする**: origin/main を基点に `reset --soft` すると、index に残った旧 tree が他レーンの変更を巻き戻す
- **`gh api` は既定で 30 件しか返さない**: 切られるのは常に最新の分なので、`--paginate` を付ける
- **テストのためだけの変更も version bump が要る repo がある**: テストが配布物に含まれる場合。精査レーンのコストに含めておく

## 実例

Claude Code plugin の marketplace のリポジトリ 1 つで、この型を運用している。

- 構成: リポジトリの `.claude/loop.md` が本体で、`.claude/loop/` に brief・ツール・記録を置く
- 統合経路: 2026-10-03〜10-16 は branch CI → main push (4 run・53 merge・escape 0)。
  2026-10-21 からローカル統合ブランチ + 一括公開を既定にし、PR + 外部 bot のレビューは起動時のオプションにした
- レーン: plugin ディレクトリ単位 + root の排他レーン
- 前身: 外部 bot の PR 往復を merge 条件にした消化ループ
- 雛形の `scripts/loopctl.py` に入れていない仕組み: ローカル統合ブランチ + 一括公開 (統合ブランチへの merge・検査中のロック・公開)・
  同じ単位の 2 本目の衝突の解消・途中成果の退避・run の間のスリープ防止 (caffeinate)・スリープを除いた集計・
  run の開始と終了の記録 (`U10`。雛形の TYPES に run_start / run_end は無い)。
  雛形の `integrate` は branch CI → main push の経路。要るようになったら足す

前身からは、次の 3 点を変えた:

- **外部 bot の PR 往復を外した**: 収束しない往復と利用上限による停止が律速だった
- **レビューを merge 前の唯一の目にした**: 高リスクのレーンでは、adversarial なレビュアーを並走させる
- **計測と自己改善を組み込んだ**: 詳細は `self-tuning.md`
