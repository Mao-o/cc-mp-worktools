# autonomous-dev

Claude Code に**無人で開発を進めさせる**ときの部品をまとめた plugin です。設計と準備の Skill、
実装を流すワークフロー、実装役とレビュー役のエージェント、プロジェクトの開発モードを知らせる hook が入っています。

| Skill | 用途 |
|---|---|
| `designing-autonomous-loops` | `/loop` と `loop.md` で回す自律ループの設計ガイド。起動形態の選び方、無人運転に耐える loop.md の必須要素、permissions のガード、worktree のサブエージェントを並列に回す型、ループの自己改善、テスト精査 |
| `improving-relentlessly` | 観点 (UI/UX・セキュリティ・不具合の温床・リファクタリングと高速化・やり込み要素・自作の観点) を替えながら何巡も監査して直す改善を準備し、`/goal` に貼る 1 行を出す。終わった改善の振り返りも行う |
| `pacing-dev-workflows` | 実装のワークフローを、慎重 (実装 → レビュー → 直し) と大胆 (実装だけを続けて流し、レビューは統合後に後追い) で使い分ける手引き。モードの宣言、下のワークフローの引数、agent に当てる model / effort の目安、統合の手順、後追いレビューの印 |
| `improving-implementer-agent` | 実装役のエージェントが報告に書いた不便を集計し、定義の改訂案を作って起票する |

| ワークフロー | 用途 |
|---|---|
| `autonomous-dev:dev-fast` | レーン (1 レーン = 1 つの linked worktree) ごとにチケットを実装だけで流す。`careful: true` のチケットだけ、レビュー → 直し 1 回 → 再確認 |
| `autonomous-dev:dev-careful` | 全チケットで、実装 → レビュー → 直し 1 回 → 再確認 |
| `autonomous-dev:review-sweep` | レビューなしで統合した範囲 (`base..head`) を後追いで読み、反証を通った指摘だけ返す。読むだけで、起票は呼び出した側がする |

| エージェント | 用途 |
|---|---|
| `autonomous-dev:implementer` | brief に従って、指定された作業ディレクトリで実装・検証し、専用の worktree なら commit して、定型の報告を返す (sonnet・xhigh。Read / Edit / Write / Bash / Skill) |
| `autonomous-dev:reviewer` | 渡された変更を読み、自分で確かめた欠陥だけを返す。何も編集しない (opus・high。Read / Bash) |

| hook | 動き |
|---|---|
| SessionStart | プロジェクトの開発モードを解決し、結果と model / effort の目安の表を数行で会話に出す |
| PreToolUse (`Skill`) | `autonomous-dev:implementer` の中からの Skill 呼び出しだけを見て、公式ドキュメントを調べる 3 つ (同じ marketplace の plugin `llms-docs` のもの) 以外を止める。メインのセッションとほかのサブエージェントには何もしない |
| SubagentStop | `autonomous-dev:implementer` の報告から「implementer へのフィードバック」節を抜き出し、plugin のデータ置き場に追記する |

## インストール

```
/plugin marketplace add Mao-o/cc-mp-worktools
/plugin install autonomous-dev@mao-worktools
```

## designing-autonomous-loops と improving-relentlessly の関係

どちらも「人が見ていない間に Claude が作業を続ける」ための枠組みですが、向きが逆です。

- `designing-autonomous-loops` は、**既にある課題を消化する**ループを設計します。課題が尽きたら止まり、仕事を作り出さないことを重視します
- `improving-relentlessly` は、**監査で課題を掘り出し続ける**改善を準備します。監査の方法を替えても新しい重大な指摘が出なくなるか、上限の回数で止まります

無人運転に共通して要るもの (停止条件・状態のファイルへの外部化・人の判断が要る事項の回し方・Git の方針など) は、
`skills/designing-autonomous-loops/references/unattended-run-checklist.md` を正本にしています。
`improving-relentlessly` の手順書のひな形がどの項目をどこで満たし、どこが欠けているかは、
`skills/improving-relentlessly/references/charter-conformance.md` にあります。

## 開発モード (慎重 / 大胆)

プロジェクトの `CLAUDE.md` (無ければ `AGENTS.md`) に、行の先頭から 1 行で宣言します。

```markdown
開発モード: fast — レビューは統合後にまとめて行う。保存したデータを消す・書き換える変更だけは、統合の前にレビューする。
```

- `fast`: 実装の後ろにレビューの段を足さず、統合後に `autonomous-dev:review-sweep` で後追いします
- `careful`: チケットごとに、実装 → レビュー → 直しをつなぎます
- 宣言が無い・値が `fast` / `careful` 以外・両方がある、はすべて `careful` として扱います

SessionStart hook は、セッションの cwd と、そこから上へたどって最初に見つかるリポジトリの root の
`CLAUDE.md` / `AGENTS.md` / `CLAUDE.local.md` / `.claude/CLAUDE.md` を読みます (1 ファイルにつき先頭の 512 KiB まで)。
宣言として読むのは行の先頭にあるものだけで、コードフェンスの中と、文の途中に出てくるものは読みません。
出力は 20 行に満たない Markdown で、起動・compact・resume のたびに出ます。hook の出力は指示としての力が弱いので、
実装を流す前に Skill `pacing-dev-workflows` を読み込むよう、出力の最後で案内しています。

ワークフローは Workflow ツールに `name` と `args` を渡して流します。引数は Skill `pacing-dev-workflows` にあります。
引数が足りないと、何も流さずに使い方を返します。実装役は渡された worktree に commit しますが、push と merge はしません。

plugin を入れた直後・更新した直後のセッションには、エージェントとワークフローが見えていません。`/reload-plugins` か
セッションの再起動の後に使います。レビュー役が見えていないとき、ワークフローは同じレビューを素のエージェントで流し、
返り値にそう書きます。実装役が見えていないときは、そのレーンを止めて理由を返します。

## 実装役のフィードバック

`autonomous-dev:implementer` は、報告の最後に「implementer へのフィードバック」(道具・権限・定義の不便を 0〜3 行) を書きます。
SubagentStop hook がこの節だけを抜き出し、`${CLAUDE_PLUGIN_DATA}/implementer-feedback/implementer.jsonl` に 1 実行 1 行で
追記します。1 行には、節の本文のほかに、作業ディレクトリのパス・セッションとエージェントの ID・model が入ります。
plugin を更新しても残り、アンインストールすると消えます (`claude plugin uninstall --keep-data` で残せます)。外へは送りません。

Skill `improving-implementer-agent` は、この記録を集計して定義の改訂案を作ります。plugin の中の定義は書き換えず、
案はその環境にあるトラッカーへ起票します (起票先の探し方は、下の振り返りの改訂案と同じです)。

## improving-relentlessly が書くもの

- 対象リポジトリの `.claude/improve/<観点>/` に、手順書 (`charter.md`) と状態ファイル (`state.md`)。
  無視されていなければ `git rev-parse --git-path info/exclude` が指すファイル (通常は `.git/info/exclude`。
  linked worktree では共通の git dir 側) に `.claude/improve/` を足し、追跡ファイルは変えません
- 振り返りの数字の記録は、plugin のデータ置き場 (`${CLAUDE_PLUGIN_DATA}/improving-relentlessly/history/`)。
  plugin を更新しても残ります。アンインストールすると消えます (`claude plugin uninstall --keep-data` で残せます)。
  plugin 本体のファイルは書き換えません
- 振り返りで出た Skill の改訂案は、その環境にあるトラッカーへ起票します。別リポジトリへ起票する仕組み
  (この plugin のソースが起票先として既に登録されているときだけ)、この plugin のソースのリポジトリのトラッカー
  (利用者自身のリポジトリのときだけ。clone があるだけでは数えません)、対象リポジトリのトラッカーの順に探し、
  起票先を利用者に確かめます。どれも無いときは、上の記録に案を書きます。作者のリポジトリの GitHub Issues は、
  選べる候補としていちばん下に出すだけで、既定の推奨にはしません

`/goal` はモデルからは開始できないので、Skill が出した 1 行を貼るのは利用者です。改善が走っている間のコミットは、
利用者が `/goal` で与えた許可として手順書に書かれます (push はしません)。

## 同梱スクリプト

`skills/designing-autonomous-loops/scripts/` の 2 本はひな形で、対象のリポジトリへ写して使います。ほかは plugin の中からそのまま使います。

| スクリプト | 用途 |
|---|---|
| `loopctl.py` | 並列レーン型のループの状態記録・統合のひな形。プロジェクト固有の箇所 (docstring の冒頭に列挙) を書き換えて使う |
| `test_inventory.py` | Python unittest の棚卸し (テストごとの時間・重複と族) |
| `skills/pacing-dev-workflows/scripts/sweep_mark.py` | 後追いレビューの「ここまで読んだ」の印。ローカルの git ref `refs/dev-review/reviewed` に持ち、追跡ファイルは足さない |
| `skills/improving-implementer-agent/scripts/feedback_report.py` | 実装役のフィードバックの集計 (読むだけ) |

`loopctl.py` の integrate は `fcntl.flock` で排他を取るので、macOS / Linux で使います (Windows は対象外。
fcntl の無い環境では integrate だけがエラーで止まります)。

## 外部送信

plugin のコード (hook・同梱スクリプト) が送るものはありません。hook は、プロジェクトの 4 つのファイルを読んで結果を会話に出すことと、
実装役のフィードバックを plugin のデータ置き場に書くことだけを行います (hook の出力は会話に入るので、Claude Code 本体が
Anthropic の API へ送ります)。Skill の指示で Claude が外へ書き込むのは、利用者が選んだ次の場合だけです。

- 振り返りの改訂案・実装役の定義の改訂案の起票: 書き出し先に GitHub Issues を選ぶと、Claude が `gh` で起票します。候補にはこの plugin のソースのリポジトリ (公開) が入ります (利用者自身のリポジトリでなければ、推奨にはしません)。本文に対象プロジェクトの名前・パス・機能名は書きません
- 監査役に Codex を選んだとき: Claude が Codex CLI に監査させ、Codex CLI が対象リポジトリの内容を OpenAI へ送ります
- 同梱の `loopctl.py` は、写した先で `git push` と `gh` (CI の起動) を使います。plugin からは起動しません
