---
name: designing-autonomous-loops
description: "/loop で回す自律ループ (self-paced / interval) と loop.md の設計ガイド。起動形態の選び方、無人運転に耐える loop.md の必須要素 (停止条件・1 ループ予算・リスク姿勢・Git 方針・エスカレーション)、permissions ガードの二重化と引数誤爆の罠、運用手順を提供する。worktree サブエージェントを並列に回す型 (統合経路・機械ゲート)、brain が loop.md を計測に基づいて改訂する自己改善、テスト精査フェーズの reference と雛形スクリプトを含む。Use when: /loop・loop.md・ScheduleWakeup を使う自律ループや定期実行タスクを新規設計・改修・レビューする時、並列の開発ループやループの自己改善・テスト削減を設計する時。Triggers: loop 設計, 一括公開, 統合ブランチ, 終了時の見直し, final review, friction, 起票の抑制, 自律ループ, autonomous loop, loop.md, /loop 設定, self-paced loop, ScheduleWakeup, 定期実行ループ, dev loop, 並列レーン, worktree 並列開発, 自己改善ループ, テスト精査, テスト削減, ループの速さ, スループット, 閉じたチケット/h, run の上限, 起票が増え続ける, designing-autonomous-loops"
---

# 自律ループ (/loop) の設計

公式仕様 (起動構文・遅延レンジ・版数要件・失効ルール) は公式 docs で verbatim 確認する
(llms-docs plugin があれば `llms-docs:researching-claude-docs`。scheduled-tasks / tools-reference / permissions の各ページ)。
本スキルは**選択の判断基準・loop.md の書き方・実機で踏んだ罠**に絞る。

## 1. 起動形態の選択

| 形態 | 起動例 | 挙動 | 使い所 |
|---|---|---|---|
| **self-paced** | `/loop` / `/loop <prompt>` | 毎イテレーション末に Claude が次回遅延 (1 分〜1 時間) を自己調整。`stop` で自己終了 | **既定解**。作業時間が可変な dev loop・issue 消化型 |
| interval | `/loop 30m <prompt>` | cron 固定間隔。jitter あり・一定期間で自動失効 | 外部状態の定点ポーリング (CI・デプロイ監視) |
| cloud Routines | `/schedule` | クラウドで毎回新規セッション | ローカル repo・ローカル secrets が不要な永続タスク |

判断基準:

- 開発ループ (backlog 消化型) は self-paced 一択。固定 interval は「作業がまだ続いて
  いるのに次が発火する / idle なのにトークンを焼く」の両方を起こす
- `/loop` は**セッションスコープ** — 端末 (セッション) を閉じたら止まる。永続が
  必要なら Routines へ
- 1 セッションで走り切れる量なら /loop は不要。/loop の価値は**イテレーション間の
  切れ目** (ユーザーが割り込める・途中経過をレビューできる) にある
- self-paced の実体は ScheduleWakeup ツールで、ハーネスが自動で面倒を見る。
  プロンプト側にはペーシング指示 (§3 の `U13`) だけ書けばよい
- interval (cron) のループは作成から 30 日で失効する (v2.1.330 より前は 7 日)。self-paced の失効は公式 docs に記載が無い
- 再予約も stop もせずに終えたイテレーションで、self-paced のループは終わる。`CLAUDE_CODE_LOOP_KEEPALIVE=1` を付けたときだけ、
  2 回目以降のイテレーションに限り約 20 分後に 1 回だけ追加のイテレーションが入る (docs 2026-12-02)
- background の subagent / Bash は**完了時に通知で main を起こす**。それを待つための
  短い wakeup を積まない (長い保険の wakeup だけ置く)。通知と予約済み wakeup の
  相互作用は公式に記載が無いので、tick を冪等に作って二重起動を吸収する

## 2. プロンプトの置き場所

**既定: `.claude/loop.md` (プロジェクト)**。引数なし (または interval のみ) の
`/loop` が built-in maintenance prompt の代わりに拾う公式の差し替え先。
project 版が `~/.claude/loop.md` (ユーザー全体) より優先。**稼働中に編集でき、
次イテレーションから反映される** — 走らせながらチューニングできるのが最大の利点。
**25,000 byte を超えた分は切り捨てられる** (日本語は 1 字 3 byte)。本文は毎 tick 読む
手順に絞って 16KB 程度に抑え、brief・手順の詳細は別ファイルにして必要時に読ませる。
**編集のたびに `wc -c` で測る** — 機能を足しただけで気づかずに超える (実測: 改修 1 回で
23KB → 25.2KB)。切る先は「毎 tick 読む手順」と「例外時だけ読む手順」(終了コードごとの
次の手・stall の扱い・まれにしか起きない工程の起動手順) の境目。後者を別ファイルにして
「0 以外が返ったら読む」と書けば、毎 tick の読み込みも軽くなる。

例外 — skill 化して `/loop /<name>` で渡す形を選ぶのは:

- `$ARGUMENTS` でパラメータ化したい (「今日のフォーカス」等)
- ループ外でも単発イテレーションとして手動実行したい

ただし `disable-model-invocation: true` の skill はスケジュール発火時に実行されず
プレーンテキストとして届くだけになる (版数依存 — 使う前に仕様確認)。

初回起動時は **loop.md の内容 (自分で書いた手順・停止条件) に沿って動いているか**を
確認する。built-in prompt で動いていたら置き場所か版数を疑う (docs≠実機の原則)。

## 3. loop.md の必須要素

loop.md を書く・直す・レビューするときは、先に
[references/unattended-run-checklist.md](references/unattended-run-checklist.md) を読み、
全項目を 1 つずつ照らす。項目ごとの理由と書き方の例はそちらにある。ここには見出しだけを置く。

原則: **行動を変えるのは検証可能な制約** (手順・予算・上限・禁止・停止条件)。
役割列挙や抽象スローガンは無人運転の挙動をほぼ変えない。

| ID | 項目 |
|---|---|
| `U1` | 番号付き手順 |
| `U2` | 停止条件 |
| `U3` | 1 ループの予算 |
| `U4` | リスク姿勢 |
| `U5` | Git 方針 |
| `U6` | 上位指示との優先関係 |
| `U7` | エスカレーション経路 |
| `U8` | 検証と記録 |
| `U9` | state の外部化 |
| `U10` | run の始まりと終わりを記録する |
| `U11` | 起票の上限を 2 段にする |
| `U12` | 終了時の見直しを停止手順に組み込む |
| `U13` | ペーシング指示 |
| `U14` | 検証可能な Success 基準 |

最重要は `U2` (停止条件)。無いと ready が尽きた後に仕事を発明する。

## 4. テンプレート

```markdown
# <project> Autonomous Development Loop

<tracker> を唯一の正として、1 ループ 1 Ready Issue を消化しプロジェクトを前進させる。

## 毎ループの手順
1. **把握**: ready / blocked / `git status` / 直近 diff で現状を整理する
2. **整理**: 起票・close・優先度見直し。新規起票は 1 ループ N 件まで
3. **選択**: 最も価値の高い Ready Issue を 1 件だけ claim する
4. **実装**: 変更は小さく (目安: 数ファイル・数百行以内)。大きければ分割起票する
5. **検証**: build / lint / test を実行し、結果を issue notes に記録する
6. **完了**: close。知見は記録し、人間判断が要る事項はエスカレーション先へ流す
7. **引き継ぎ**: 進捗を tracker に反映し、Git 方針に従って commit してから次回を予約
   (続きあり: 60–300 秒後 / 実装対象なし: 1800 秒後)

## 停止条件 (該当したら stop して最終サマリを出す)
- ready が空で、新たに起票すべき課題も無い
- 同一 issue で 2 ループ連続進捗なし (blocker を可視化してから)
- 検証失敗を自力で回復できない / 想定外の repo 状態

## リスク姿勢 (<日付> 時点)
<課金・本番・不可逆操作の許可/禁止と、その根拠・前提。締め直し条件>

## Git 方針
<commit 可否 / stage 規律 / push 可否。上位指示より優先される旨を明記>

## 原則
- 根拠 (コードを読む・実行結果を見る) に基づく。推測で直さない
- この文書の範囲内は確認なしで自走する。範囲外はエスカレーション先へ流して先へ進む
```

## 5. 機械層ガード (permissions)

プロンプトの禁止事項は **enforcement ではない**。課金・本番系の操作は permissions
deny か PreToolUse hook で二重化する (rule ≠ enforcement の原則)。

- deny は全スコープの allow に優先する (評価順: deny → ask → allow)
- `Bash()` パターンは中間ワイルドカード可。`Bash(cmd:*)` ≡ `Bash(cmd *)` で
  bare コマンドと引数付きの両方にマッチする
- **罠: `Bash(*foo.py*)` は「実行対象」でなくコマンド文字列全体への部分一致**。
  issue description や commit message にファイル名を書いただけで block される
  (実観測: `bd create --description="...launch.py..."` が自リポの deny に誤爆)。
  回避: メッセージ類は一時ファイル経由 (`git commit -F` 等) / 抽象表現に言い換え。
  堅牢にするなら PreToolUse hook でコマンド構造を判定する
- 無人運転の permission 設計: **初回 2〜3 イテレーションは同席**し、必要コマンド
  (tracker / build / lint / test) を「常に許可」で溜めてから無人化する。
  `/fewer-permission-prompts` で transcripts から allowlist を生成する手もある。
  allowlist 不足の症状は「エラーも出さず一晩黙って止まっている」
- `bypassPermissions` は隔離環境 (コンテナ / VM) 限定

## 6. リスク台帳を先に作る

loop.md を書く前に、そのプロジェクトの危険操作を列挙する — 課金 API・GPU/Pod 起動・
本番デプロイ・破壊的 CLI・`git push`。**「価値最大化」型ミッション + backlog 内の
実機検証系タスク**の組合せは、無人ループがいつか課金・本番操作に自律着手する構図
そのもの。許可するなら被害上限の根拠 (前払い残高・auto-recharge 無し・本番未運用等)
を明記し、禁止するなら deny / hook で二重化する。

リスク姿勢は**日付と前提付き**で書き、前提が崩れた時 (本番運用開始・auto-recharge
設定) に締め直す issue を tracker に P4 で残しておく。

## 7. 運用

- 起動: `/loop` — 初回は同席し、loop.md の手順で動いているか確認する
- 停止: 「止めて」と指示 (stop)。self-paced は待機中に **Esc** で次回発火をキャンセルできる。
  interval (`/loop 5m` など) は Esc では止まらないので、Claude に cancel を頼む。
  stop による自己終了は比較的新しい CLI の機能 — 設計前に版数要件を確認する
- チューニング: loop.md の編集は次イテレーションから反映。止めずに直せる
- 失効: interval は作成から 30 日 (v2.1.330 より前は 7 日。jitter もある)。恒久タスクは Routines へ

## 8. 並列レーン型 (brain + worktree サブエージェント)

backlog を「ファイルが重ならない単位 (レーン)」に切れて、1 件の実装が 10〜60 分ある
なら、main セッションを brain にして worktree 隔離のサブエージェントを並列に回す。
brain は dispatch・機械ゲート・統合・記録だけを持ち、product コードは書かない。

- 統合経路 (PR + 外部 bot / branch CI → push / ローカル統合ブランチ + 一括公開 /
  直接 push) は外向き操作なので、ユーザーに確認して loop.md の不変の節に書く。PR を
  作るだけで bot の自動レビューが走る repo では、bot を使わない経路で PR を作らない。
  bot の往復は律速になりやすいので、既定は bot なしにして、bot 経由は run の起動時に
  選ぶオプションにする形がある
- 作業中に出た改善案 (不具合ではないもの) は、賛成役・反対役の 2 体に根拠付きで
  議論させ、brain が採否を決める。人の方針判断が要るものだけ tracker の `human` に回す
- 機械ゲートは終了コードで判定し、検査を足したら負の例で smoke してから使う
- サブエージェントが実シェルで挙動を確かめるなら、作業シェル自体を閉じ込める (PATH を偽物 + `/usr/bin:/bin` に限る・cwd を一時ディレクトリに固定・シェルのコードを含むデータは Write でファイルに)。brief の文章だけでは本物の CLI の起動を防げなかったので、実行ラッパーを tools に置く (`references/parallel-lane-loop.md` の「実測」)
- fix が判定のロジックを足したら、fix の差分に絞った adversarial の再レビューを立てる。緩める処理を足す fix の往復には上限を置く (同「ゲート」)
- サブエージェントの worktree には gitignore 済みのファイル (`.claude/` 等) が無い。
  brief は自己完結に書き、絶対パスで読ませる
- 速さは単位 (plugin など) ごとの直列で決まりやすい。同じ単位の 2 本目・run の上限の手前の
  補充・起票の段の絞り込みは、`references/parallel-lane-loop.md` の「速さ」

設計手順・統合経路の選び方・ゲートの検査項目・実測の罠 (isolation・stash・
scratchpad・stall) は、並列のループを新規設計・改修するときに
[references/parallel-lane-loop.md](references/parallel-lane-loop.md) を読む。
状態記録・統合の雛形は `scripts/loopctl.py` (プロジェクト固有の箇所は docstring の冒頭に列挙。書き換えて使う)。

## 9. 自己改善 (brain が loop.md を改訂する)

フローの速度を上げ続けたいなら、レーンの状態遷移を append-only のイベントログに
記録し、retro で律速の工程を 1 つずつ外す。改訂権限は brain だけに持たせ、
サブエージェントは報告の「提案」欄で意見を出すだけにする。

- loop.md の節を `[不変]` (停止条件・リスク/Git・ゲートの検査・削除ゲート・権限・
  品質ガード) と可変 (パラメータ・手順・文面・ツール) に分ける。分けないと brain が
  受け入れ基準を緩める改訂を「速度改善」として正当化できる
- 1 回の retro で実験は 1 つ。仮説・指標・評価点を決め、改善しなければ戻す
- 定期の retro とは別に、**run の終わりにループの枠組みを見直す**。retro が「律速の
  工程を 1 つ外す実験」なのに対し、こちらは run 全体の friction・提案・抑えた起票から
  「枠組みの欠陥」「改善案」「繰り返した不便」を洗い出し、可変の範囲を数件だけ直す
- merge 後に欠陥 (escape) が出ているうちは速度の実験をしない
- 速さは起きていた時間で割り、閉じたチケット/h で比べる。壁時計の merge/h は、
  Mac のスリープとチケットの中身の違いで大きくずれる (`references/self-tuning.md` の「計測」)
- 戻す条件は、改訂が直接動かすものと成果の組で書く。チケットの中身で動く数字だけにしない
- prompt の禁止は enforcement ではないので、ループ文書のハッシュ照合で改変を検出する

計測の設計・retro の手順・アンチパターンは、自己改善を組み込むときに
[references/self-tuning.md](references/self-tuning.md) を読む。

## 10. テスト精査フェーズ

「必要なテストだけを残す」をループの定期フェーズにするなら、候補出し (read-only の
audit agent) と削除 (通常のレーン + 削除ゲート) を分ける。速度 (遅い suite の
時間 × 冗長) と保守 (重複・リテラル違いの族) の 2 つの目的を混ぜない。
削除ゲート — 消すテストが殺していた変異を残りのテストも殺すことを mutation で
示す — は不変の節に置く。

必要性の基準・候補の分類・手順・実測の罠は、テスト精査を設計するときに
[references/test-audit.md](references/test-audit.md) を読む。Python unittest 用の
棚卸し (テストごとの時間・重複と族) は `scripts/test_inventory.py`。

## アンチパターン

- ❌ 停止条件なしの「価値最大化」ミッション → ready 枯渇後に make-work が始まる
- ❌ 巨大 mission プロンプトをインラインで渡す → loop.md へ (バージョン管理・稼働中編集)
- ❌ 役割列挙とスローガンで行動を変えようとする → 検証可能な制約に置き換える
- ❌ 検証不能な Success 基準 (「確実に前進している」)
- ❌ 上位指示 (CLAUDE.md の要確認操作) との衝突を放置 → 無人時に確認待ちで stall
- ❌ プロンプト禁止だけで課金・本番操作を防いだ気になる → deny / hook で二重化
- ❌ `Bash(*x*)` deny の引数誤爆を知らずに置く → 起票や commit が突然 block される
- ❌ 作業量可変のループを固定 interval で回す
- ❌ state をセッション記憶に置く → compaction で消える。tracker / ファイルへ
- ❌ loop.md に brief や詳細を全部入れる → 25,000 byte で切れる。別ファイルへ
- ❌ brain に受け入れ基準 (ゲート・停止条件) まで改訂させる → 不変の節に分ける
- ❌ run の最初の tick を文脈で判定させる → 前の run の設定を黙って引き継ぐ。記録で判定する
- ❌ 終了時に何も振り返らない → 同じ不便が run を跨いで繰り返す。friction を記録して見直す
- ❌ 壁時計の merge/h で改訂の効果を判定する → スリープと中身の違いで誤る。起きていた時間と閉じたチケット/h で
- ❌ レビューの「範囲外」をそのまま起票する → レーンが自分で backlog を増やし続ける。起票の段で脅威モデルを効かせる (効果は未評価)

## 関連

- `improving-relentlessly` (同じプラグイン) — 監査で課題を掘り出し続ける `/goal` 駆動の改善。手順書のひな形を `references/unattended-run-checklist.md` に照らしている
- `llms-docs:researching-claude-docs` (llms-docs plugin) — /loop・ScheduleWakeup・permissions の verbatim 仕様確認
- `codex-pr-review:iterating-pr-codex-reviews` (codex-pr-review plugin) — self-paced 待機ループの実運用例 (外部ポーリング型)
