---
name: improving-implementer-agent
description: "この plugin の実装サブエージェント autonomous-dev:implementer の定義を、実作業で溜まったフィードバックから見直す手順を提供する。plugin の SubagentStop hook が記録した「implementer へのフィードバック」を集計スクリプトで読み、同じ不便が 2 実行以上で出たものから改訂案を作り、利用者の承認を得て、その環境にあるトラッカーへ起票する。plugin の中の定義は書き換えない (反映は plugin のソースのリポジトリでの作業)。Use when: implementer の定義を見直す・改善する、implementer のフィードバックや不便の記録を確認する、implementer の tools・model・effort・本文を変えたい。Triggers: implementer 改善, implementer のフィードバック, implementer の改訂, 実装サブエージェントの改善, implementer.md, improving-implementer-agent"
---

# implementer の定義の改訂案を作る

## 仕組み (どこに何があるか)

| もの | 場所 |
|---|---|
| 定義 | `${CLAUDE_PLUGIN_ROOT}/agents/implementer.md` (frontmatter の `# rev:` が版。呼び出し方と各値の理由は frontmatter のコメント)。**読むだけ**。plugin を更新すると置き換わる |
| Skill の制限 | `${CLAUDE_PLUGIN_ROOT}/hooks/implementer_skill_gate.py` (plugin の PreToolUse hook。implementer の中からの Skill 呼び出しだけを見て、`ALLOW` に無いものを止める) |
| 記録 | `${CLAUDE_PLUGIN_DATA}/implementer-feedback/implementer.jsonl` (1 実行 1 行。plugin を更新しても残る) |
| 記録する hook | `${CLAUDE_PLUGIN_ROOT}/hooks/collect_implementer_feedback.py` (plugin の SubagentStop hook) |
| 集計 | `${CLAUDE_SKILL_DIR}/scripts/feedback_report.py` (読むだけで、何も書き換えない) |
| 対応済みの台帳 | `${CLAUDE_PLUGIN_DATA}/implementer-feedback/marks.md` (起票した・見送った項目の ID。無ければ最初に書くときに作る) |
| 定義の改訂履歴 | [references/revisions.md](references/revisions.md) — 版ごとの変更と理由。過去に試して効かなかった直し方を確かめるときに読む |
| plugin のソース | `${CLAUDE_PLUGIN_ROOT}/.claude-plugin/plugin.json` の `repository` (改訂案の起票先を決めるときに使う) |

記録の 1 行が持つもの: `key` (実行ごと) / `status` (`ok`・`none`・`missing_section`・`no_report`) / `items` (`tag`・`text`) / `rev` / `model` / `cwd` / `agent_id` / `session_id` / `ts`。項目の ID は `<key>.<番号>` (番号は items の 1 始まり)。

hook は記録するだけで、定義は書き換えない。この Skill も、plugin の中のファイルを書き換えない。書くのは台帳だけ。

## 手順

コピーして進める:

```
- [ ] 1. 集計を読む
- [ ] 2. 候補を選ぶ
- [ ] 3. 直し方を決める
- [ ] 4. 改訂案を作り、承認を得る
- [ ] 5. 起票して、台帳に書く
- [ ] 6. (ソースのリポジトリで頼まれたときだけ) 反映して確かめる
```

### 1. 集計を読む

```bash
python3 "${CLAUDE_SKILL_DIR}/scripts/feedback_report.py" --data "${CLAUDE_PLUGIN_DATA}"
```

台帳と改訂履歴の `addressed:` / `dismissed:` に無い項目が、タグごとに件数と実行数つきで出る (`--all` で対応済みも出す)。

### 2. 候補を選ぶ

- 同じ不便 (言い回しが違っても中身が同じもの) が **2 実行以上**で出ていれば候補にする。1 回だけのものは保留して次回に持ち越す (dismissed にしない)
- 1 回でも候補にするもの: 作業が止まった `[権限]`、定義の指示どおりにすると誤る `[定義]`
- `missing_section` が続くなら、それ自体を候補にする (フィードバック節の指示が brief の報告形式に負けている)
- rev が古い記録は、その後の改訂で直っていないかを先に見る (定義の `# rev:` と [references/revisions.md](references/revisions.md))

### 3. 直し方を決める

| 不便の出どころ | 直す場所 |
|---|---|
| `[道具]` 足りない / 余分 | 定義の frontmatter の `tools`。Skill を足す・外すなら、制限の hook の `ALLOW`。足す前に、Bash で代われないか、足すと何が見えるようになるか (MCP なら全 MCP ツール) を書き出す |
| `[権限]` | 利用者の permission や別の hook が止めたなら、その持ち主の課題にする。定義で直るのは「その操作をしない・こう書く」と言える場合だけ |
| `[定義]` | 本文の該当行を直す。行を足す前に、曖昧な行の言い換えや削除で済まないかを考える |
| `[依頼]` | 呼び出し側の brief の問題。「brief に X が無ければ Y を先に確かめる」の 1 行で済むときだけ本文に足す。それ以外は brief の持ち主 (ループの brief、ワークフローの `common`) への提案にし、dismissed (理由: 定義の外) にする |
| `[下調べ]` | どのリポジトリでも同じなら、本文に 1 行足す。リポジトリごとに違うものは定義に書かず dismissed にする (そのリポジトリの brief か `common` に入れるよう、利用者に伝える) |

定義の本文はサブエージェントの system prompt になり、利用者の CLAUDE.md と rules も一緒に読み込まれる。どの利用者の環境でも成り立つ行だけを案にする。

### 4. 改訂案を作り、承認を得る

- 改訂案に並べるもの: 現行との差分 (変更前 / 変更後)、元になった項目の ID と件数、期待する効果、副作用 (増える context、見えるようになる道具)
- 案の本文には、記録の `cwd`・プロジェクトの名前・コードの断片を写さない (起票先が公開の場のことがある)。不便は、どのプロジェクトでも通じる言葉に直して書く
- 利用者に案を見せ、AskUserQuestion で「起票する / 直して起票する / 見送る」を聞く。利用者が同席していない作業 (自律ループなど) では起票せず、案を報告に残す

### 5. 起票して、台帳に書く

- 起票先は固定しない。`${CLAUDE_PLUGIN_ROOT}/skills/improving-relentlessly/references/retrospective.md` の「書き出し先を探す」と「確認する」の順に候補を探し、利用者に確かめてから起票する (どれも無ければ、台帳に案を書く)
- 起票した項目は、台帳 (`${CLAUDE_PLUGIN_DATA}/implementer-feedback/marks.md`) に 1 行ずつ足す。ID は集計の出力からそのまま写す

```markdown
## 2026-01-15 (定義 rev 3)
- addressed: 0123456789abcdef.1 0123456789abcdef.2 — <起票先と番号>、<何を変える案か 1 行>
- dismissed: fedcba9876543210.1 — <理由: 定義の外・リポジトリ固有 など>
```

- 見送った項目も、理由と一緒に `dismissed:` で書く (次の集計から外れる)
- 記録 (jsonl) は消さない。改訂の前後の比較に使う

### 6. 反映して確かめる (ソースのリポジトリで頼まれたときだけ)

案を定義に反映するのは、plugin のソースのリポジトリでの作業になる。利用者に反映まで頼まれ、そのリポジトリを編集できるときだけ行う。そのリポジトリの検査と手順に従う。

- `agents/implementer.md` を編集し、frontmatter の `# rev:` を 1 つ上げる。frontmatter のコメント (選んだ理由の注記) も合わせて直す
- [references/revisions.md](references/revisions.md) の先頭側に節を足す (書き方はファイルの冒頭にある)
- サブエージェントの定義はセッションの起動時に読み込まれる。編集したセッションのまま呼んでも前の版が動くので、別のセッションで 1 回呼んで確かめる

```bash
( cd <使い捨ての git リポジトリ> && claude -p "<autonomous-dev:implementer を 1 回呼ぶ指示>" \
    --plugin-dir <編集した plugin のディレクトリ> \
    --output-format stream-json --verbose --permission-mode auto < /dev/null > run.jsonl )
```

- stdin は `/dev/null` にし、`--permission-mode auto` で起動する (`acceptEdits` はサブエージェントの起動を承認できずに止まる)
- `run.jsonl` の最初の `init` 行の `agents` に `autonomous-dev:implementer` があること、サブエージェントの記録 (セッションの記録の `subagents/` の下) で、道具の一覧と model・effort が frontmatter どおりであることを見る
- 制限の hook を変えたら、許可していない Skill を implementer に 1 回呼ばせ、止まることを見る
- 記録に 1 行増えたことを確かめる (`--plugin-dir` で起動した plugin のデータ置き場は、導入済みの plugin のものとは別になる)

次に改訂するときに、前の改訂の「確認」欄 (同じ不便が消えたか) を書き足す。
