# Changelog

## 0.1.0

初版。marketplace / plugin を作る側の支援を、手元のプロジェクト用の skill・rule・シェルスクリプトから plugin に移した。

- Skill 6 本: `scaffolding-plugins` / `reviewing-marketplace-entries` / `validating-plugins` / `managing-plugin-installs` /
  `verifying-plugin-hooks` / `checking-plugin-manifest-spec`
- スクリプト 5 本 (`scripts/`): ひな形の生成 2 本、一括 validate、plugin の一覧、再 probe (`probe_cli_spec.py`)
- Hook: `.claude-plugin/marketplace.json` / `plugin.json` を Write / Edit したあとに `claude plugin validate` をかけ、
  error / warning のときだけ `additionalContext` で伝える (PostToolUse、block しない)
- 移植にあわせて変えた点:
  - スクリプトをシェルから Python (標準ライブラリのみ) に書き直した。`jq` に依存しない。対象の marketplace root を
    引数で受ける (既定は cwd。スクリプトの置き場所から marketplace を探さない)
  - ひな形の生成から、対話の入力・owner の既定値・`git init` をやめた。`--owner` と `--description` を必須にした
  - plugin 名の予約 (CLI 2.1.332 が error にする、Anthropic 自身の plugin と見間違える名前) を生成前に検査する。
    marketplace 名の予約の一覧を docs の現行の一覧に合わせた
  - plugin のひな形に `CHANGELOG.md` と install の行つきの README を足した (README に install の行が無いと
    validate が Advice を出す)。hook のひな形をシェルから Python にした
  - hook は validate の出力から「Plugin directory checks」の塊を落としてから判定する (移植元は `warning` の文字列を
    grep していたため、icon が無いだけで warning と取り違えていた)。error でも block しない
  - 一括 validate は marketplace.json の entry をたどる (`metadata.pluginRoot` にも対応)。entry の無い plugin
    ディレクトリと、手元に実体の無い source を報告する
  - 仕様リファレンスを、CLI 2.1.332 (2026-12-01) で実測し直した内容にした。entry と plugin.json の version が同じ値なら
    warning が出ないこと、marketplace 名 `claude-plugins-official` に validate が何も言わないこと、`claude plugin
    marketplace remove` に `--scope` があることを確かめて足した
