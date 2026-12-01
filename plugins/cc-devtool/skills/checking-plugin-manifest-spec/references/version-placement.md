# version をどこに書くか

結論: **plugin の `version` は plugin.json にだけ書き、marketplace の entry には書かない。**
リリースのたびに plugin.json の `version` を上げる。

確認: docs 2026-12-01 (`plugins/marketplace-reference` / `plugins/loading`) / CLI 2.1.332 実測。
手元の CLI と食い違ったら `claude plugin validate` の結果を信じる。確かめ直すには
`probe_cli_spec.py` の `version-*` の場面を見る (同じディレクトリの `validate-behavior.md`)。

## 事実

version の解決順 (最初に値があるものが使われる。docs):

1. plugin.json の `version`
2. marketplace entry の `version`
3. source から決まる値 (git 系は commit SHA の先頭 12 文字、`archive` は SHA-256 の先頭 12 文字、
   `npm` と git でないローカルのディレクトリは `unknown`)

- `version` を書くと **pin** になる。上げない限り、push しても既存の利用者には更新が届かない
  (同じ version 文字列なら cache のまま)。例外は `command` source で、version に生成物の hash が常に含まれる (docs)
- `version` を書かないと、git 系の source と git で管理された marketplace の中の相対パスでは、
  commit ごとに別の version 扱いになる (docs)

validate の挙動 (2.1.332 実測):

| 書き方 | validate |
|---|---|
| plugin.json だけに書く | 何も出ない |
| entry だけに書く (plugin.json に無い) | `plugins[0] plugin.json → version: No version specified` の warning |
| 両方に書き、値が違う | `plugins[0].version: Entry declares version "X" but ... plugin.json says "Y" ... the entry version is silently ignored` の warning |
| 両方に書き、値が同じ | 何も出ない |
| どちらにも書かない | plugin.json 側の warning |

## plugin.json 側にまとめる理由

1. plugin.json に version が無い限り validate が warning を出す。warning を 0 に保てば、本当の欠落
   (description / author の書き忘れなど) が埋もれない
2. 両方に書くと plugin.json の値が使われる。値が同じなら validate は何も言わないので、片方だけ上げ忘れた
   ときに初めて warning になる。二重に持つ理由が無い
3. commit SHA に任せる (version を書かない) より、semver で意図してリリースを管理できる

## 書き方

```json
// marketplace.json の entry
{
  "name": "example-plugin",
  "source": "./plugins/example-plugin",
  "description": "..."
}
```

```json
// plugins/example-plugin/.claude-plugin/plugin.json
{
  "name": "example-plugin",
  "version": "0.1.0",
  "description": "..."
}
```

github / url / npm などの source でも、plugin.json 側に書く。

## 確認の履歴

| 日付 | CLI | 結果 |
|---|---|---|
| 2026-04-12 | 2.1.101 | 当時の docs は「相対パスの plugin は entry に version を書け」と指示し、CLI は plugin.json に無いと warning を出していた (逆向きの指示) |
| 2026-06-13 | 2.1.175 | docs から上の指示が消え、解決順と「両方に書くのは避けよ」だけになった |
| 2026-08-16 | 2.1.233 | docs の注意書きの文言が変わった (規範は同じ)。`command` source が pin の例外として追記された |
| 2026-12-01 | 2.1.332 | 「両方に書くのは避けよ」の注意書きが docs から消え、「plugin.json が優先され、validate が warning を出す」に変わった。値が違うと warning、**同じなら何も出ない**ことを実測した |
