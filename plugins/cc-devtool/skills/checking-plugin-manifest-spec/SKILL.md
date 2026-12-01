---
name: checking-plugin-manifest-spec
description: |
  Claude Code の marketplace.json / plugin.json に何を書けるか、version をどこに書くか、どの名前が予約されているか、
  `claude plugin validate` の出力をどう読むかを、確かめた CLI の版と根拠 (実測 / docs のみ) つきで引く仕様リファレンス。
  記述が古くなったときに手元の CLI で確かめ直す再 probe スクリプトを同梱する。
  Use when: manifest のキーが使えるか・効くかを判断する、version の置き場所を決める、marketplace 名や plugin 名が
  予約に当たるかを確かめる、validate の warning / error の意味を調べる、CLI を上げたあとで仕様の記述を確かめ直す。
  Triggers: marketplace.json の仕様, plugin.json の仕様, manifest のキー, version の置き場所, 予約名, reserved name,
  Unknown field, Unrecognized keys, source の種類, strict, displayName, engines, 再 probe, CLI の仕様変更
allowed-tools: Read Bash(python3 "${CLAUDE_PLUGIN_ROOT}/scripts/probe_cli_spec.py")
---

# plugin manifest の仕様リファレンス

marketplace / plugin の manifest について、公式 docs と CLI の実測を突き合わせた記述をまとめている。
記述は CLI が上がると古くなる。各項目に確かめた CLI の版・日付・根拠の種類を付けてあるので、
判断に使う前にそれを見る。

## 守ること

- **食い違ったら `claude plugin validate` の結果を信じる。** docs と公式の例と CLI は食い違うことがある
- **validate が何も言わないことは、その設定が効く根拠にならない。** 未知のキーも load 時に無視されるだけ。
  効くかどうかは起動して確かめる (verifying-plugin-hooks skill)
- **予約名は validate が網羅しない。** marketplace 名は docs の一覧も見る
- 件数 (「source は N 種類」など) を前提にしない。形は増える

## どこを読むか

| 知りたいこと | 読むファイル |
|---|---|
| marketplace.json / entry / plugin.json に書けるキー、source の形、marketplace 名と plugin 名の予約 | [references/marketplace-schema.md](references/marketplace-schema.md) |
| version を plugin.json と entry のどちらに書くか、両方に書くと何が起きるか | [references/version-placement.md](references/version-placement.md) |
| validate の出力の構造、directory checks の塊、オプション、よく出る指摘、確認の履歴、再 probe の使い方 | [references/validate-behavior.md](references/validate-behavior.md) |

## 記述を確かめ直す

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/probe_cli_spec.py"
```

一時ディレクトリに試験用の marketplace を場面ごとに作って `claude plugin validate` にかけ、新しいキーを受理するか・
未知のキーをどう扱うか・version を二重に書いたときの warning・予約名の扱いを出力する。終わったら一時ディレクトリを
消す。結果を references/validate-behavior.md の「再 probe スクリプト」の表と比べ、違っていれば references の
記述が古い。利用者に報告するときは、手元の `claude --version` と食い違った場面を添える。

## 答え方

1. 該当する references の節を読み、記述に付いた版・日付・根拠を確かめる
2. 手元の CLI の版 (`claude --version`) が記述の版と違い、答えがその差に左右されるなら、再 probe を走らせるか、
   その場で最小の manifest を作って `claude plugin validate` にかける
3. 「docs のみ」の項目は、CLI では確かめていないと添えて答える
