---
name: reviewing-marketplace-entries
description: |
  marketplace.json の plugin entry と、対応する plugin.json を公式仕様と CLI の実測に照らしてレビューする。
  必須キー・source の形・plugin.json との食い違い (name / description / keywords)・version の二重指定・
  予約名・validate が黙認する未知のキーを優先度順に洗い出し、直し方を示す。
  Use when: marketplace の entry を追加・変更したあとで確かめる、公開前に marketplace.json を見直す、
  entry と plugin.json の食い違いを探す。
  Triggers: entry をレビュー, marketplace エントリ確認, plugin 登録内容チェック, marketplace.json のレビュー,
  review marketplace entry, entry と plugin.json の不一致
allowed-tools: Read Grep Glob Bash(python3 "${CLAUDE_PLUGIN_ROOT}/scripts/list_plugins.py")
---

# marketplace entry のレビュー

## 手順

1. 対象の marketplace root で一覧を出し、食い違いの当たりを付ける (cwd が marketplace root のとき):

   ```bash
   python3 "${CLAUDE_PLUGIN_ROOT}/scripts/list_plugins.py"
   ```

   別の場所なら `--root <marketplace root>` を付ける。entry ごとに plugin.json の version と、
   食い違い (`!` の行: plugin.json が無い・name / description / keywords の違い・entry 側の version) を出す
2. `.claude-plugin/marketplace.json` と、対象の entry が指す `plugin.json` を Read で読む
3. 下のチェックリストを順に見る。根拠に迷ったら checking-plugin-manifest-spec skill の references を読む
4. 見つけたものを優先度順に報告し、直し方を示す。直すのは利用者が了承してから
5. 直したら `claude plugin validate .` (marketplace root) を走らせる。cc-devtool の hook が入っていれば編集のたびに
   自動で走る

## チェックリスト

### 必須

- [ ] `name` が kebab-case (`^[a-z][a-z0-9]*(-[a-z0-9]+)*$`) で、marketplace の中で一意
- [ ] `name` が plugin.json の `name` と一致する
- [ ] `name` が Anthropic 自身の plugin と見間違える名前でない (`claude-` / `cc-plugin-` で始まるなどは validate の
      error、`claude` / `anthropic` / `anthropics` が語としてどこかに入るのは warning。規則は checking-plugin-manifest-spec
      skill の `marketplace-schema.md` の「名前の予約」)
- [ ] `source` が `./` で始まる相対パスか、docs にある source object。相対パスは `../` で marketplace root の外へ出ない
      (`metadata.pluginRoot` も marketplace の中を指す。外を指すと validate が error にする)
- [ ] 相対パスの `source` が実在し、`.claude-plugin/plugin.json` を持つ

### 強く推奨

- [ ] `description` が entry と plugin.json の両方にあり、同じ値 (install 前の一覧は entry の値を表示する。
      entry から省くと plugin.json の値には戻らない)
- [ ] `keywords` を書くなら entry と plugin.json で同じ値
- [ ] `description` が何をする plugin かを具体的に書いている (部品の種類ときっかけ: 「PostToolUse で〜」など)
- [ ] `category` が既存の entry と揃った語彙

### version

- [ ] entry に `version` が無い。plugin.json にだけある
      (両方にあると plugin.json の値が使われる。値が同じなら validate は何も言わず、片方だけ上げ忘れたときに初めて
      warning になる)
- [ ] リリースする変更なら plugin.json の `version` を上げている (上げないと既存の利用者に更新が届かない)

### validate が黙認するもの

- [ ] 未知のキーが無い。validate は warning を出すだけで、load 時には無視される (書いても効かない)
- [ ] marketplace 名が予約名でない。validate は予約名を網羅しない (docs の一覧にある名前でも何も言わないことがある)

### 互換

- [ ] 要求する CLI の版の下限があるキー (`displayName` / `defaultEnabled` / `engines` / `headers` など) を使うなら、
      利用者の CLI の版を考えた。`engines` は古い CLI では marketplace 全体を拒否させる。版の下限は
      checking-plugin-manifest-spec skill の `marketplace-schema.md` にある
- [ ] top-level の `description` / `version` を使うなら、利用者の CLI がそれを受理する版か
      (古い CLI は error にする。`metadata.description` なら古い CLI でも通る)

## 報告の形

```
## review: <marketplace 名> / <plugin 名>

- 必須: OK / NG n 件
- 強く推奨: OK / NG n 件
- version: OK / 要対応
- validate が黙認するもの: なし / n 件
- 互換: OK / 要確認

(NG ごとに: 何が・なぜ問題か・直し方)
```

関連: version の配置方針は自分で決めず、この plugin の方針 (plugin.json だけに書く) に合わせる。
plugin repo の PR 前に version bump・CHANGELOG・テストの漏れを機械的に止めたいなら、同じ marketplace の
`verify-plugin-release` plugin が担う。
