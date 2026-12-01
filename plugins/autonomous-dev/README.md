# autonomous-dev

Claude Code に**無人で開発を進めさせる**ときの、設計と準備の Skill をまとめた plugin です。
hook は持たず、Skill を呼んだときだけ働きます。

| Skill | 用途 |
|---|---|
| `designing-autonomous-loops` | `/loop` と `loop.md` で回す自律ループの設計ガイド。起動形態の選び方、無人運転に耐える loop.md の必須要素、permissions のガード、worktree のサブエージェントを並列に回す型、ループの自己改善、テスト精査 |
| `improving-relentlessly` | 観点 (UI/UX・セキュリティ・不具合の温床・リファクタリングと高速化・やり込み要素・自作の観点) を替えながら何巡も監査して直す改善を準備し、`/goal` に貼る 1 行を出す。終わった改善の振り返りも行う |

## インストール

```
/plugin marketplace add Mao-o/cc-mp-worktools
/plugin install autonomous-dev@mao-worktools
```

## 2 つの Skill の関係

どちらも「人が見ていない間に Claude が作業を続ける」ための枠組みですが、向きが逆です。

- `designing-autonomous-loops` は、**既にある課題を消化する**ループを設計します。課題が尽きたら止まり、仕事を作り出さないことを重視します
- `improving-relentlessly` は、**監査で課題を掘り出し続ける**改善を準備します。監査の方法を替えても新しい重大な指摘が出なくなるか、上限の回数で止まります

無人運転に共通して要るもの (停止条件・状態のファイルへの外部化・人の判断が要る事項の回し方・Git の方針など) は、
`skills/designing-autonomous-loops/references/unattended-run-checklist.md` を正本にしています。
`improving-relentlessly` の手順書のひな形がどの項目をどこで満たし、どこが欠けているかは、
`skills/improving-relentlessly/references/charter-conformance.md` にあります。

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

`skills/designing-autonomous-loops/scripts/` にあります。どちらもひな形で、対象のリポジトリへ写して使います。

| スクリプト | 用途 |
|---|---|
| `loopctl.py` | 並列レーン型のループの状態記録・統合のひな形。プロジェクト固有の箇所 (docstring の冒頭に列挙) を書き換えて使う |
| `test_inventory.py` | Python unittest の棚卸し (テストごとの時間・重複と族) |

`loopctl.py` の integrate は `fcntl.flock` で排他を取るので、macOS / Linux で使います (Windows は対象外。
fcntl の無い環境では integrate だけがエラーで止まります)。

## 外部送信

plugin のコード (hook・常駐) が送るものはありません。Skill の指示で Claude が外へ書き込むのは、利用者が選んだ次の場合だけです。

- 振り返りの改訂案の起票: 書き出し先に GitHub Issues を選ぶと、Claude が `gh` で起票します。候補にはこの plugin のソースのリポジトリ (公開) が入ります (利用者自身のリポジトリでなければ、推奨にはしません)。本文に対象プロジェクトの名前・パス・機能名は書きません
- 監査役に Codex を選んだとき: Claude が Codex CLI に監査させ、Codex CLI が対象リポジトリの内容を OpenAI へ送ります
- 同梱の `loopctl.py` は、写した先で `git push` と `gh` (CI の起動) を使います。plugin からは起動しません
