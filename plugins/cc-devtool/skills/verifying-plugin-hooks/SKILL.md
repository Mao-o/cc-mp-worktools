---
name: verifying-plugin-hooks
description: |
  開発中の plugin を `claude --plugin-dir` で読み込み、Bash から headless (`claude -p`) で起動したセッションの中で、
  hook が matcher どおりに発火し `${CLAUDE_PLUGIN_ROOT}` が展開されて期待どおりの出力を返すかを確かめる手順。
  起動の規律 (`--permission-mode auto` と `< /dev/null` が必須) と、検証用の repo の置き場所・設定の隔離・
  `$TMPDIR` の汚染などの既知の罠、stream-json のイベントログの読み方を扱う。
  Use when: hook が発火するか確かめる、plugin を実機で検証する、validate は通るのに hook が動かない、
  nested の claude を Bash から起動する前。
  Triggers: hook が発火するか確認, hook の動作検証, plugin を実機で検証, nested claude, claude -p で検証,
  --plugin-dir, --permission-mode, headless claude, matcher の確認, include-hook-events
---

# hook を実機で確かめる (`--plugin-dir` + headless 起動)

`claude plugin validate` は manifest の形しか見ない。matcher が実際に dispatch されるか、`${CLAUDE_PLUGIN_ROOT}` が
展開されるか、hook の出力が Claude に届くかは、単体テストや hook への envelope の直接投入でも確かめられない。
「validate は通るのに hook が一度も発火しない」は起こりうるので、起動して確かめる。

## `--plugin-dir` の性質

- そのセッションだけ plugin を読み込む。settings には何も書かない (チームへの共有には使えない)
- 同じ名前の plugin がインストール済みでも、`--plugin-dir` の版が優先される (managed で強制された plugin を除く)
- インストール済みの別の plugin も同時に読み込まれる (下の「既知の罠」)

## 起動の形

```bash
claude -p "<確かめたい操作をさせる指示>" \
  --plugin-dir <plugin root の絶対パス> \
  --permission-mode auto \
  --output-format stream-json --include-hook-events --verbose \
  < /dev/null > run.jsonl 2> run.stderr
```

### `--permission-mode auto` と `< /dev/null` は外さない

| mode | 起きること |
|---|---|
| `auto` | **これを使う**。classifier が操作ごとに判断し、headless でも止まらない |
| `acceptEdits` | subagent の起動 (Agent ツール) を自動で承認できず、headless では許可の入力を待って止まったままになる |
| `bypassPermissions` | 呼び出し側が auto mode のとき、その classifier が危険な agent の作成として拒否する |

- `< /dev/null` は、stream-json / `--verbose` のときの標準入力待ちと `no stdin data received` の warning を避けるため
- **auto mode が使えない環境では、`--permission-mode auto` を渡してもエラーにならず Manual (`default`) で始まる** (docs)。
  headless の Manual では、承認の要るツール呼び出しが拒否されるので、hook が発火する前に編集そのものが起きない。
  `run.jsonl` の最初の `"subtype": "init"` の行の `permissionMode` が `auto` になっているかを必ず確かめる。
  使えない条件 (管理者の無効化・対応していないモデルや provider) は [references/known-pitfalls.md](references/known-pitfalls.md)
- この規律は、Bash から nested の `claude` を起動するすべての経路に当てはまる (plugin がバックグラウンドで起動する経路も含む)
- macOS には GNU の `timeout` が無い。制限時間は呼び出し側の道具 (Bash ツールの timeout など) で掛ける

## 指示文 (プロンプト) の作り方

- 1 つの操作だけをさせる (「Edit ツールで X に Y を足す。ほかのツールは使わない」)
- 受け取った hook の出力 (additionalContext) をそのまま引用させると、Claude に届いたことまで確かめられる
- **いちばん厳しい条件を選ぶ。** たとえば「Bash 経由の変更を検出できるか」を確かめるなら、きれいなファイルではなく
  既に変更済みのファイルを同じバイト数で書き換えさせる。易しい条件では素朴な実装でも通ってしまう
- 大きなファイルを 1 回で書かせない (nested 側が考え込んで時間切れになる)

## 結果の読み方

`run.jsonl` の 1 行が 1 イベント。hook の結果は `subtype` が `hook_response` の行で、`hook_name`
(例: `PostToolUse:Edit`)・`stdout` (hook が返した JSON)・`exit_code`・`outcome` が入る。

```bash
python3 - run.jsonl <<'EOF'
import json, sys
for line in open(sys.argv[1], encoding="utf-8"):
    e = json.loads(line)
    if e.get("subtype") == "hook_response" and e.get("stdout"):
        print(e.get("hook_name"), e.get("exit_code"), e["stdout"][:2000])
    if e.get("type") == "result":
        print("RESULT:", e.get("result", "")[:2000])
EOF
```

- 同じイベントに複数の hook が登録されていると、`hook_started` / `hook_response` がその数だけ出る。自分の hook は
  `stdout` の中身で見分ける
- イベントログの形は CLI の版で変わる。フィルタが空振りしたとき、「発火しなかった」のか「形が変わった」のかは
  区別できない。`hook_started` の行が出ているかと、`run.jsonl` を目で見て確かめる
- hook が state ファイルを書く種類なら、**state の中身のほうが強い証拠**になる。「その hook が動かないと書かれない値」が
  入っていれば、それで発火が確定する

既知の罠 (検証用 repo の置き場所・設定の隔離・`$TMPDIR` の汚染・外部 CLI の差し替え) は
[references/known-pitfalls.md](references/known-pitfalls.md) にある。起動する前に読む。

## 報告すること

- 起動したコマンド (plugin のパスは伏せてよい) と、確かめた条件
- 自分の hook の `hook_response` (exit code と stdout の要点) と、nested 側が引用した内容
- 発火しなかった場合は、`hook_started` が出たかどうか
