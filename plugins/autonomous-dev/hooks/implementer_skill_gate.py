#!/usr/bin/env python3
"""PreToolUse hook (matcher "Skill"): この plugin の implementer サブエージェントが呼べる Skill を絞る。

登録: hooks/hooks.json の PreToolUse (matcher "Skill")
理由: サブエージェントの `tools` に `Skill(<名前>)` と書いても絞り込みは効かず、Skill ツール全体と一覧の
      全件が付く。plugin のエージェントでは frontmatter の `hooks` も読まれない。そこで plugin の hook が
      入力の `agent_type` を見て、implementer の中からの呼び出しだけを判定する。

- `agent_type` が implementer でない呼び出し (メインのセッション・ほかのサブエージェント) には何も出さない
- 許可リストに無い Skill は permissionDecision "deny" で止め、理由をモデルに返す
- 入力が読めないなどの内部の失敗では何も出さずに exit 0 (止めない)。目的は実装役の寄り道を減らすことで、
  安全の境界ではない
"""
from __future__ import annotations

import json
import sys

AGENT = "autonomous-dev:implementer"
ALLOW = {
    "llms-docs:researching-claude-docs",
    "llms-docs:researching-library-docs",
    "llms-docs:researching-cloudflare-docs",
}


def decide(payload: object) -> dict | None:
    """deny の出力を返す。止めないときは None。"""
    if not isinstance(payload, dict) or payload.get("agent_type") != AGENT:
        return None
    tool_input = payload.get("tool_input")
    raw = tool_input.get("skill") if isinstance(tool_input, dict) else None
    name = raw.strip().lstrip("/") if isinstance(raw, str) else ""
    if name in ALLOW:
        return None
    shown = name.encode("unicode_escape").decode("ascii")[:80]
    reason = (
        f"implementer が呼べる Skill は {', '.join(sorted(ALLOW))} だけ。"
        f"'{shown}' は使わずに作業を続け、要ったなら報告のフィードバックに [道具] として書く。"
    )
    return {"hookSpecificOutput": {
        "hookEventName": "PreToolUse",
        "permissionDecision": "deny",
        "permissionDecisionReason": reason,
    }}


def main() -> None:
    try:
        payload = json.loads(sys.stdin.buffer.read().decode("utf-8", errors="replace") or "{}")
        out = decide(payload)
        if out is not None:
            sys.stdout.write(json.dumps(out, ensure_ascii=True) + "\n")
    except Exception:  # noqa: BLE001 — 内部の失敗では止めない
        pass


if __name__ == "__main__":
    main()
    sys.exit(0)
