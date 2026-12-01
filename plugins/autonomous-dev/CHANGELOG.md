# Changelog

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
    宣言が無い・値が読めない・fast と careful が混ざる、はすべて careful
  - PreToolUse (Skill): `autonomous-dev:implementer` の中からの Skill 呼び出しだけを見て、公式ドキュメントを調べる 3 つ以外を止める。
    メインのセッションとほかのサブエージェントの呼び出しには何もしない
  - SubagentStop: `autonomous-dev:implementer` の報告から「implementer へのフィードバック」節を抜き出し、plugin のデータ置き場に
    1 実行 1 行で追記する
- 移植にあわせて直した点:
  - ワークフローが指すエージェントの種類名を、plugin の名前つき (`autonomous-dev:implementer` / `autonomous-dev:reviewer`) にした。
    素の名前だと、利用者やプロジェクトが持つ同じ名前の別の定義を拾う
  - 実装役の定義の frontmatter にあった hook を plugin の hook に移した (plugin のエージェントでは frontmatter の hook が読まれない)
  - フィードバックの記録が、構造化出力つきで呼ばれた実行 (ワークフローからの呼び出し) の報告も読むようにした。
    移す前は、この形の実行の報告を読めていなかった
  - ワークフローで実装役を起動できなかったとき (plugin を入れた直後で種類が見えていない、など) に、レーンが理由を残さずに
    落ちていたのを、理由を `not_done` に入れて止まるようにした
  - `improving-implementer-agent` は、定義を直接書き換えるのをやめ、改訂案をその環境のトラッカーへ起票する形にした
    (起票先の探し方は `improving-relentlessly` の振り返りと同じ)。対応済みの項目の台帳は plugin のデータ置き場に置く
  - 特定の環境のパスと、この plugin の外にある rule・個人の Skill への参照を除いた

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
