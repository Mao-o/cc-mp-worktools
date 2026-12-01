#!/usr/bin/env python3
"""PostToolUse(Write|Edit) hook: manifest を編集したあとに `claude plugin validate` をかける。

- 対象は `.claude-plugin/marketplace.json` と `.claude-plugin/plugin.json` だけ。`.claude-plugin/` の
  親ディレクトリ (marketplace root か plugin root) を validate する
- error / warning があるときだけ、その出力を `additionalContext` で Claude に伝える。block はしない
- 成功時は何も出さない。`claude` が無い・時間切れ・想定外の例外もすべて何も出さずに exit 0
- `claude plugin validate` が毎回出す「Plugin directory checks ...」の塊 (README / LICENSE / icon など、
  終了コードを変えない提出向けの検査) は落とす。整形と分類は scripts/kit_common.py と共有する
- validate にはパスを argv で渡す (shell を通さない)
- stdin / stdout は UTF-8 の bytes で読み書きする (ロケールの文字コードに依存しない)
- validate は DISABLE_TELEMETRY=1 と CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=1 を足した環境で起動する
  (自動で走る validate を外へ接続させない。ほかの環境変数は引き継ぐ)
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

# hooks.json の timeout (秒) より短くして、時間切れでも自分で exit 0 できるようにする。
# validate は 2.1.332 の実測で 1 回 0.5〜0.6 秒 (plugin 10 個の marketplace root でも同じ)。
VALIDATE_TIMEOUT = 20
MAX_OUTPUT_CHARS = 6000
TARGET_NAMES = ("marketplace.json", "plugin.json")
# 既定の設定の validate は api.anthropic.com とログの受け口へ接続する。この 2 つで接続が 0 件になり、
# 出力と終了コードは変わらないことを 2.1.333 で確かめた (README の「外部送信」)。
QUIET_ENV = {"DISABLE_TELEMETRY": "1", "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1"}

_SCRIPTS_DIR = Path(__file__).resolve().parent.parent.parent / "scripts"


def _load_common():
    if str(_SCRIPTS_DIR) not in sys.path:
        sys.path.insert(0, str(_SCRIPTS_DIR))
    import kit_common

    return kit_common


def target_dir(payload: dict) -> Path | None:
    """validate するディレクトリ。対象外なら None。"""
    tool_input = payload.get("tool_input")
    if not isinstance(tool_input, dict):
        return None
    raw = tool_input.get("file_path")
    if not isinstance(raw, str) or not raw:
        return None
    path = Path(raw)
    if not path.is_absolute():
        cwd = payload.get("cwd")
        if not isinstance(cwd, str) or not cwd:
            return None
        path = Path(cwd) / path
    if path.name not in TARGET_NAMES or path.parent.name != ".claude-plugin":
        return None
    root = path.parent.parent
    try:
        # 3.11 / 3.12 の is_dir() は読めないディレクトリで PermissionError を投げる
        if not root.is_dir():
            return None
    except (OSError, ValueError):
        return None
    return root


def build_message(kit_common, root: Path, returncode: int, output: str) -> str | None:
    stripped = kit_common.strip_directory_checks(output)
    level = kit_common.classify_validate(returncode, stripped)
    if level == "ok":
        return None
    if len(stripped) > MAX_OUTPUT_CHARS:
        stripped = stripped[:MAX_OUTPUT_CHARS] + "\n... (以降を省略。全文は claude plugin validate を直接実行して確かめる)"
    kind = "error" if level == "error" else "warning"
    head = f"cc-devtool: manifest の編集後に `claude plugin validate {root}` が {kind} を出した (exit {returncode})。"
    return f"{head}\n{stripped}"


def find_claude() -> str | None:
    """PATH の絶対パスの要素だけから claude を探し、絶対パスで返す。

    "." や空の要素 (相対の要素) は使わない。使うと、hook の cwd や cwd=root の起動先 (編集された marketplace。
    他人の clone でもありうる) に置かれた claude を走らせうる。
    """
    dirs = [p for p in os.environ.get("PATH", "").split(os.pathsep) if p and os.path.isabs(p)]
    found = shutil.which("claude", path=os.pathsep.join(dirs))
    return os.path.abspath(found) if found else None


def run(payload: dict) -> str | None:
    """出力する JSON 文字列 (何も出さないときは None)。"""
    root = target_dir(payload)
    if root is None:
        return None
    claude = find_claude()
    if claude is None:
        return None
    kit_common = _load_common()
    try:
        proc = subprocess.run(
            [claude, "plugin", "validate", str(root)],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            stdin=subprocess.DEVNULL,
            timeout=VALIDATE_TIMEOUT,
            cwd=str(root),
            env={**os.environ, **QUIET_ENV},
        )
    except (OSError, subprocess.SubprocessError):
        return None
    message = build_message(kit_common, root, proc.returncode, (proc.stdout or "") + (proc.stderr or ""))
    if message is None:
        return None
    return json.dumps(
        {"hookSpecificOutput": {"hookEventName": "PostToolUse", "additionalContext": message}},
        ensure_ascii=False,
    )


def main() -> int:
    try:
        # stdin / stdout は UTF-8 の bytes で読み書きする (ロケールの文字コードに依存すると、非 UTF-8 の
        # ロケールで日本語の通知が UnicodeEncodeError になり黙って消える)
        payload = json.loads(sys.stdin.buffer.read().decode("utf-8") or "{}")
        if not isinstance(payload, dict):
            return 0
        out = run(payload)
        if out:
            sys.stdout.buffer.write(out.encode("utf-8"))
            sys.stdout.buffer.flush()
    except Exception:  # noqa: BLE001 — hook は何が起きても作業を止めない
        return 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
