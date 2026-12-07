# codex-pr-review

GitHub の PR に付く **Codex の自動レビュー** (`chatgpt-codex-connector[bot]`) を待ち、指摘に対応して
`@codex review` で再レビューを依頼する、という往復を Claude Code に回させるための Skill です。

- Skill: `iterating-pr-codex-reviews` — 待ち方・指摘の優先度・merge 前の確認・打ち切り方の手順
- 同梱スクリプト (`scripts/`):

| スクリプト | 用途 |
|---|---|
| `pr-codex-status.sh <PR> [SINCE]` | reviews / inline 指摘 / 全箇所のリアクション / Codex のエラーコメント / mergeable / checks を 1 回で集計する |
| `pr-codex-trigger.sh <PR> [サマリ本文 or ファイル]` | 修正サマリと `@codex review` を**別々のコメント**で投稿する。パスに見える引数 (空白を含まない 1 語で、`/`・`~`・`./`・`../` で始まるか `.md` / `.txt` / `.markdown` で終わる) でファイルが無いときは、何も投稿せずに exit 2 で止まる。空白を含む引数は本文として投稿する |
| `pr-commit-safe.sh <メッセージファイル> [--keep]` | `git commit -F` のラッパー。commit メッセージの本文が Bash を検査する hook に引っかかる環境向け |

## インストール

```
/plugin marketplace add Mao-o/cc-mp-worktools
/plugin install codex-pr-review@mao-worktools
```

## 前提

- GitHub リポジトリに Codex の GitHub App が入っていて、PR に自動レビューが付くこと
- `gh` が認証済みであること
- 待機は `ScheduleWakeup` (`/loop` の動的ペース) を使う想定です

## この Skill が扱う罠

実際の運用で踏んだものを手順に織り込んであります。

- Codex は問題が無いとき、コメントを残さず **PR 本文への 👍 リアクションだけ**で終わることがある。
  コメントや review だけを見ていると永遠に待つ
- **利用上限や内部エラーは issue comment で届き**、リアクションも付かない。`pr-codex-status.sh` は
  最新の `@codex review` 以降に Codex のエラーコメントがあれば `Codex verdict: ERROR` と出す。
  エラーのコメントからはどの依頼への応答かを決められないので、応答を待たずに再 trigger した後に前の依頼への
  エラーが届いても `ERROR` と出る。最新の trigger より前に依頼があるときは、`前の依頼 (…) へのエラーかもしれない`
  と最新の trigger への Codex のリアクションを添える (verdict は `ERROR` のまま)
- **PR 本文の 👍 は前のサイクルのものが残る** (同じ人の同じリアクションは 1 つしか付かない)。
  `pr-codex-status.sh` の verdict は最新の `@codex review` 以降の Codex の応答 (review /
  リアクション / エラーコメント) だけで決める。PR 本文のリアクションは trigger が無い初回だけ数える
- **応答を待たずに再 trigger すると、前の依頼の結果が後から届く**。前の `@codex review` への 👍 や、
  依頼時より前の head への review は最新の依頼の結果と数えず、最新の依頼が 👀 の間は `PROCESSING` と出す
- draft で作って commit を足してから ready にした PR は、Codex の 👍 だけでは `STALE` のままになる
  (trigger が無いときの基準は PR を作った時刻)。ready にした後に `pr-codex-trigger.sh` で依頼を出すと、
  依頼時の head が書き添えられ、その head への 👍 で `PASSED` になる
- 依頼時の head の書き添えが無い依頼 (手で `@codex review` を投稿した、初回の自動レビュー) は commit の
  日時で STALE を判定し、`latest cycle:` の行に `依頼時の head 不明: commit 日時で判定` と出す。
  その `PASSED` は、依頼の後に push していないことを確かめてから使う
- `gh api` は既定で 30 件しか返さず、切られるのは常に最新の応答。スクリプトはすべて
  `--paginate` で取得する
- `@codex review` にサマリを混ぜたり、review への返信で依頼したりしても再レビューは走らない。
  `pr-codex-status.sh` は本文が `@codex review` だけのコメントを依頼 (trigger) と数える。前後の空白
  (半角スペース・タブ・改行) は落として比べ、ほかの語を含むコメントは数えない
- コマンドを静的に解析する hook などでは、Codex が「別の書き方ならすり抜けられる」という指摘を
  出し続けて収束しないことがある。打ち切り基準を先に決め、脅威モデルを明記して区切る

verdict の判定は、本物の GitHub / Codex では確かめていない仮定に拠っています (テストの fixture で
置いている): Codex は処理した `@codex review` コメントに 👀 / 👍 を付ける、issue comment の id は
投稿順に増える、前後に空白や改行の付いた `@codex review` も Codex は依頼として処理する、Codex の
エラーコメントにはどの依頼への応答かが書かれていない、`gh api --jq` の式が失敗したとき (本文が null の
コメントなど) の `gh` は 0 以外の終了コードで終わる (テストの偽の `gh` はそう返す。スクリプトは `set -e` で
verdict を出さずに止まる)。迷う形は `PASSED` を出さない側に倒してあります
(例外は書き添えの無い依頼で、commit の日時で代用します)。

## 外部送信

`gh` 経由で GitHub API を呼びます。`pr-codex-trigger.sh` は PR にコメントを投稿します
(引数で渡したサマリと `@codex review`)。それ以外のスクリプトは読み取りのみです。

## 要件

- bash / gh / git
