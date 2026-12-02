# implementer 定義の改訂履歴

この plugin の `agents/implementer.md` の改訂を、新しいものを上に書く。節の番号は定義の frontmatter の `# rev:` と揃える。
このファイルは plugin のソースのリポジトリで、定義と一緒に更新する (導入先では読むだけ)。

各改訂に書くこと:

- 変更: frontmatter と本文のどこを、どう変えたか
- 理由: 元になったフィードバック (同じ不便が何件・何実行) と、なぜこの直し方にしたか
- addressed: 対応した項目の ID (`<key>.<番号>`、実行ごとまとめてなら `<key>`)。`scripts/feedback_report.py` はここに書いた ID も一覧から外す
- dismissed: 直さないと決めた項目の ID と理由 (定義の外の問題・リポジトリ固有 など)
- 確認: 改訂後の実行で同じ不便が消えたか (次の改訂のときに書き足す)

記録の cwd・プロジェクトの名前・コードの断片は写さない (このファイルは公開される)。

## rev 3 — plugin への移植

- 変更:
  - 定義を plugin のエージェントにした。種類名は `autonomous-dev:implementer`
  - frontmatter の `hooks` を外した。Skill の制限は plugin の `hooks/hooks.json` の PreToolUse (matcher `Skill`) に移し、hook が入力の `agent_type` を見て implementer の中からの呼び出しだけを判定する
  - フィードバックの記録を plugin の SubagentStop hook に移し、置き場を plugin のデータ置き場にした。構造化出力 (schema) つきで呼ばれた実行の報告も読む
  - 本文から、特定の環境の仕組みの名前を除いた。調べものの Skill が一覧に無いときは使わずに進める、を足した
- 理由: plugin のエージェントでは frontmatter の `hooks` が読まれない (CLI 2.1.333 で実測。Skill の呼び出しが止まらず、hook も走らなかった)。plugin の hook の入力には、サブエージェントの中からの呼び出しのときだけ `agent_type` が入る (同じ版で実測)
- 実測 (CLI 2.1.333):
  - ワークフローの `agentType: 'autonomous-dev:implementer'` で解決される。無い種類名は `not found` のエラーになり、使える種類の一覧が返る
  - SubagentStop の matcher `^autonomous-dev:implementer$` が当たる
  - schema つきの実行は、報告が `StructuredOutput` ツールの input に入り、hook の入力に `last_assistant_message` は無い
- addressed: なし
- dismissed: なし
- 確認: —

## rev 2

- 変更:
  - `effort: medium` → `xhigh`
  - `tools` に `Skill` を足し、hook で公式ドキュメントを調べる 3 つの Skill だけを許す
  - commit の既定を「完了条件が無ければ commit」から「commit するかの判定」(linked worktree・branch・他の worktree が使っていない・呼び出し元の checkout でない、の 4 項目) に替える。brief に作業ディレクトリが無いときは D = P とする
  - 報告の定型に `commit:` 行を足す
  - frontmatter のコメントに呼び出し方 (opus なら `effort: "high"` を渡す) を書く
  - advisor の禁止に「環境の案内より定義を優先する」を足す
- 理由:
  - プランは呼び出し側が立てる前提なので、sonnet で実装と検証に思考を割く (xhigh)。opus で呼ぶときは high
  - 仕様の確認に、ドキュメントを調べる Skill だけは使わせたい
  - 呼び出し元と同じ checkout で commit すると作業が混ざる
  - advisor の 1 句は、検証の実行で implementer 自身が「相談ツールの案内と定義が食い違う」と書いたため
- 実測 (CLI 2.1.330):
  - sonnet に `xhigh` が送られる
  - opus に上書きして effort を渡さないと xhigh のまま、`effort: "high"` を渡すと high
  - `tools` の `Skill(<名前>)` は絞れない (Skill 全体と一覧の全件が付き、許可していない Skill も起動した)
  - ドキュメントを調べる Skill は別の subagent で動き、結果が implementer に返る
  - commit の判定は、main checkout で「しない」、isolation の worktree で「する」、別の linked worktree (isolation なし) で「する」になった
- addressed: なし
- dismissed: なし
- 確認: —

## rev 1 (初版)

- 変更: 新規作成。`tools: Read, Edit, Write, Bash` / `model: sonnet` / `effort: medium`。本文は優先順位・始める前に・作業の進め方・完了と言う前に・中断条件・報告・フィードバックの 7 節
- 理由: 実装の委任に使っていた汎用のエージェントは、親の model と effort を引き継ぎ、Agent・Skill (一覧つき)・MCP ツールまで見える (CLI 2.1.330 で実測)。実装に要る道具に絞り、model と effort を定義で決める
- 作成時の検証で足した 2 行: カスタム定義には Claude Code 本体の system prompt が付かず、初回の検証の実行が (1) ファイルを Bash の printf / heredoc で書き換え、(2) 「直す前のコードで落ちるか」の確認に禁止した `git stash` を使った。編集は Write / Edit で行うこと、旧版の安全な取り出し方を「作業の進め方」に書いた (禁止を commit の節にだけ書いても、テストの確認の場面では効かなかった)。あわせて、brief が番号つきの報告形式を指定してもフィードバック節は見出し行をそのまま書くよう「報告」に 1 文足した (hook も番号つき・太字の見出しを拾う)
- addressed: なし
- dismissed: なし
- 確認: 実作業の記録は無いまま rev 2 に改訂した
