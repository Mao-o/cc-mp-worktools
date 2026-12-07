# Changelog

## 0.2.0

`pr-codex-status.sh` の verdict の誤りと、`pr-codex-trigger.sh` がサマリのファイルの無いパスを投稿していた
不具合を直した (挙動の変更あり、minor bump)。

- `pr-codex-status.sh`: Codex の応答を待たずに次の修正を push して再 trigger したとき、前の
  `@codex review` への 👍 が最新の trigger より後に届くと、新しい head がまだ 👀 でも `PASSED` と出ていた。
  前の trigger コメントへの reaction は数えないようにした。あわせて:
  - 最新の trigger コメントに Codex の reaction があれば、それだけで 👍 / 👀 を判定する。まだ無いときは
    最新の trigger より後のコメントと inline 指摘に、trigger より後に付いたものを数える (最新の trigger より
    前の手書きの依頼などへの遅れた 👍 で `PASSED` と出さない)。PR 本文の reaction は trigger が無い
    (初回の自動レビュー) ときだけ数える
  - review は、依頼時の head (書き添え) が分かるときは、その head か現在の head への review だけを最新の
    サイクルの review と数える。依頼時より前の head への review が後から届いても、最新の依頼が 👀 の間は
    `REVIEWED` ではなく `PROCESSING` と出す。最新の依頼が 👍 でも、その review の指摘は読まれていない
    ので `PASSED` にせず `REVIEWED` と出す
  - 最新の trigger の reaction が取れないときは、verdict を出さずに止まる (ほかの箇所の 👍 で `PASSED` と
    出さない)
- `pr-codex-status.sh`: 最新の trigger に書き添え (`codex-review-head`) が無いと、前のサイクルの書き添え
  (古い head) と比べて `STALE` のまま残っていた。書き添えは最新のサイクル (1 つ前の trigger より後、最新の
  trigger より前) の中だけを見て、無ければ commit の日時で判定する
- `pr-codex-status.sh`: 依頼時の head が分からず commit の日時で判定したときは、`latest cycle:` の行に
  `依頼時の head 不明: commit 日時で判定` と出す (verdict は変えない。前に作った commit を後から push すると
  見逃すので、その `PASSED` は依頼の後に push していないことを確かめてから使う)。head の commit 日時も
  取れないときは `PASSED` ではなく `STALE` と出す
- `pr-codex-status.sh`: trigger と書き添えのサイクルは、API の並び順ではなく comment の id の順で決める
- draft で作って commit を足してから ready にした PR は、Codex の 👍 だけでは `STALE` のままになる (trigger が
  無いときの基準は PR を作った時刻のまま)。ready にした後に `pr-codex-trigger.sh` で依頼を出す手順を
  SKILL.md と README に書いた。依頼時の head が書き添えられ、その head への 👍 で `PASSED` になる
- `pr-codex-trigger.sh`: サマリのファイルのパスを渡す使い方で、ファイルが無いとそのパスの文字列を PR に
  投稿して exit 0 で終わっていた。パスに見える引数 (空白も改行も含まない 1 語で、`/`・`~`・`./`・`../` で
  始まる、または `.md` / `.txt` / `.markdown` で終わる) でファイルが無いときは、gh を呼ばずに exit 2 で
  止まる。空白を含む引数 (`/simplify の指摘に対応` など) は本文として投稿する
- verdict が拠っている仮定 (Codex は処理した trigger コメントに 👀 / 👍 を付ける、comment の id は投稿順に
  増える、など) を SKILL.md と README に書いた。本物の GitHub / Codex では確かめておらず、テストの fixture
  で置いている
- SKILL.md の verdict の表が段落で途切れていたのを直した
- テスト: 上の各場合 (前の trigger への遅れた 👍・最新の trigger より前の手書きの依頼への遅れた 👍・前の head
  への遅れた review・書き添えの無い最新の trigger・head の commit 日時の取得失敗・commit 日時で判定した表示・
  draft → ready の後の trigger・パスに見える引数と空白を含む本文) を足した。gh は既存のテストと同じ偽物で、
  取得の失敗も偽物で作る

## 0.1.2

skill の `allowed-tools` が `Bash` を単独で付与している理由を書いた (挙動の変更なし、patch bump)。

- `iterating-pr-codex-reviews` の `SKILL.md` に理由を足した。この skill が打つコマンドはどれも呼び出しごとに変わる
  引数を取り、完全一致の `Bash(<コマンド>)` では列挙できない: 同梱スクリプトは PR 番号か commit message の
  ファイルパスを必須にし (status は任意の since、trigger は任意のサマリも取る)、`gh pr ready` / `checks` / `view` /
  `merge` は手順では PR 番号を付けて打ち、対象 repo のテスト・lint のコマンドは repo ごとに違う。付与そのものは変えていない
- テスト: 単独の付与があるときだけ理由の段落があること、理由が手順で使う同梱スクリプトと `gh pr <sub>` を
  すべて名指ししていること、同梱スクリプトが最初の引数なしでは gh / git を呼ばずに Usage を出して止まること

## 0.1.1

icon と導入手順の追加 (挙動の変更なし、patch bump)。

- plugin の icon (`assets/icon.png`) を足した。`claude plugin validate` の plugin directory checks が出す `ICON_MISSING` を解消する
- README に marketplace からのインストール手順の節を足した

## 0.1.0

初版。手元のグローバル Skill として使っていた `iterating-pr-codex-reviews` を plugin に移した。

- Skill `iterating-pr-codex-reviews` と、状態確認 / 再 trigger / 安全 commit の 3 スクリプトを同梱
- 移植にあわせて直した点:
  - `pr-codex-status.sh`: Codex bot の issue comment を表示し、最新の `@codex review` 以降に
    エラー (利用上限・`Something went wrong` 等) が返っていれば `Codex verdict: ERROR` と出す。
    これまでは reaction しか見ておらず「NO REACTION」のまま待ち続けていた
  - `pr-codex-status.sh`: verdict を最新の `@codex review` 以降の Codex の応答だけで決める。
    PR 本文に残った前のサイクルの 👍 で、再レビュー中に PASSED と出ていた。trigger コメントの
    👀 / 👍 と、最新サイクルの review (`REVIEWED`) も見る。判定は Codex connector の応答に
    絞り (他の bot のコメントで誤判定しない)、`Unknown error` / 環境未設定もエラーとして扱う
    👍 / 👀 は PR body・issue comment・review comment のどれに付いても最新サイクルのものを数える。
    trigger の後に push した head は再 trigger するまで `STALE` と出す (古い 👍 で PASSED にしない)。
    GitHub の API からは push の時刻が取れないため、`pr-codex-trigger.sh` がサマリに依頼時の
    head の SHA を HTML コメントで書き添え、status はそれと現在の head を比べる (書き添えが無い
    ときだけ commit の日時で代用)。エラーコメントは trigger と同じ秒でも拾う (comment の id の順で判定)
  - Skill: マージ前のチェックを「対象 repo のテスト・lint・検証コマンド」に一般化した
    (`unittest discover` 固定をやめた)
  - `pr-codex-status.sh`: review comments のリアクション取得と最新 `@codex review` の特定に
    `--paginate` を付けた (30 件を超えると最新が欠けていた)
  - Skill: スクリプトの参照を `${CLAUDE_PLUGIN_ROOT}/scripts` にした。`since` の付け方、
    エラー時の対処、収束しないときの打ち切り方を追記した
- スクリプトのテストを追加 (`gh` を偽物に差し替えて、コメントの投稿順などを確認する)
