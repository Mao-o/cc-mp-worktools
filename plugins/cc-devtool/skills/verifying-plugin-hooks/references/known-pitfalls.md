# nested の claude で hook を確かめるときの既知の罠

## 起動の規律の根拠

| 観測 | 内容 |
|---|---|
| `acceptEdits` で止まったまま | 2026-05-29 の実測。10 分止まり、CPU 時間 6 秒、プロセスの状態は S (待ち)。subagent の起動を承認できず、許可の入力を待っていた |
| `bypassPermissions` が拒否される | 呼び出し側が auto mode のとき、その classifier が「Create Unsafe Agents」として拒否した |
| `auto` で最後まで走る | 2026-12-01、CLI 2.1.332 で `--plugin-dir` の PostToolUse(Edit) hook の発火と additionalContext の到達を確認した |

## 検証用の repo を `~/.claude` の下に置かない

`~/.claude` の配下を機密として扱う guardrail 系の plugin が入っていると、そこでの Write / Edit / `sed -i` がすべて
拒否され、検証が成り立たない。nested 側は「ツールを呼んだが拒否された」状態になり、hook が発火しなかったのか、
編集そのものが起きなかったのかも切り分けられない。

作業ツリーの外の一時ディレクトリ (`mktemp -d` など) に作る。

## `CLAUDE_CONFIG_DIR` を一時ディレクトリに差し替える隔離は失敗する

インストール済みの plugin が混ざらないように `CLAUDE_CONFIG_DIR` を一時ディレクトリへ向けると、
`Not logged in · Please run /login` で起動しない (認証情報を引けない)。

代わりに次の 2 段で汚染を避ける:

1. 確かめたい plugin だけを `--plugin-dir <絶対パス>` で足す
2. 邪魔になるインストール済みの plugin は、その plugin が用意している環境変数で止める

インストール済みの版と `--plugin-dir` の版が同時に読み込まれることもある。state の書き先が新旧で変わる改修なら、
新しい書き先に書かれたかで切り分けられる。

## `$TMPDIR` に state を書く plugin は `TMPDIR` ごと差し替える

debounce・印・回数の上限などを `$TMPDIR` に持つ plugin をそのまま確かめると、普段使いの state を消費する
(回数を使い切る、印が残る)。

```bash
export TMPDIR="$(mktemp -d)/tmpdir" && mkdir -p "$TMPDIR"
```

外部の CLI (別の AI の CLI など) を呼ぶ plugin は、その CLI の代わりの小さなスクリプトを `PATH` の前に置くと、
時間と費用をかけずに済む:

```bash
SHIM="$(mktemp -d)"
printf '#!/bin/sh\necho REVIEW_CLEAN\n' > "$SHIM/<cli 名>" && chmod +x "$SHIM/<cli 名>"
export PATH="$SHIM:$PATH"
```

## 時間切れと再開

- macOS には GNU の `timeout` が無い (`timeout 300 claude ...` は exit 127)。呼び出し側の道具で制限時間を掛ける
- 大きなファイルを 1 回で書かせると、nested 側が考え込んで時間切れになる。stream-json の `session_id` を使い、
  `--resume <session_id>` で続きから再開できる。要求する量を減らして頼み直すほうが速いことも多い
