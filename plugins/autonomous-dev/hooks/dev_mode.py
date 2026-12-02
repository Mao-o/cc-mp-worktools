#!/usr/bin/env python3
"""SessionStart hook: プロジェクトの開発モード (fast / careful) を解決し、結果と目安の表だけを数行で出す。

登録: hooks/hooks.json の SessionStart (matcher なし。compact・resume の後にも出し直す)
読むもの: セッションの cwd と、そこから上へたどって最初に見つかるリポジトリの root にある
          CLAUDE.md / AGENTS.md / CLAUDE.local.md / .claude/CLAUDE.md の `開発モード:` の行
出すもの: stdout に Markdown を数行 (会話の文脈に入る)。ファイルは書かず、外へも送らない

判定:
- 行の先頭 (箇条書きの記号・引用・太字は許す) にある `開発モード: fast` か `開発モード: careful` だけを宣言として読む。
  コードフェンスの中・HTML コメントの中・文の途中に出てくるものは宣言にしない (説明や例を拾わないため)
- 値は 1 語で読む。`fast-track` や `fast/careful`、同じ行に fast と careful の両方が出てくる宣言は、読めない値として扱う。
  宣言の形 (見出しの形を含む) で値が英字で始まらないもの (`開発モード: 慎重` など) も、捨てずに読めない値として数える
- ファイルの先頭の BOM は外して読む
- fast になるのは、読めた宣言がすべて fast のときだけ。宣言が無い・値が読めない・fast と careful が混ざる、は
  すべて careful (迷ったら慎重な側に倒す)
- 内部の失敗でも exit 0。何も決められなければ careful として出す
"""
from __future__ import annotations

import json
import os
import re
import sys

FILES = ("CLAUDE.md", "AGENTS.md", "CLAUDE.local.md", os.path.join(".claude", "CLAUDE.md"))
MAX_BYTES = 512 * 1024      # 1 ファイルで読む上限。これより後ろは見ない
MAX_PARENTS = 40            # リポジトリの root を探して上へたどる段数の上限
# コロンの後の空白は記号の後ろにだけ付ける。`[ \t]*` を 2 つ並べると、値の無い長い空白で分け方を全部試して 2 乗の時間になる
LINE = re.compile(r"^[ \t]{0,3}(?:[-*+>][ \t]+)*(?:\*\*|__)?開発モード(?:\*\*|__)?[ \t]*[:：][ \t]*(?:(?:\*\*|__|`)[ \t]*)?([A-Za-z][A-Za-z0-9_/+-]*)(.*)$")
# 宣言の形 (見出しの形を含む)。LINE で値が読めなかった行がこれに当たれば、読めない値として数える
DECL = re.compile(r"^[ \t]{0,3}(?:[-*+>][ \t]+)*(?:#{1,6}[ \t]+)?(?:\*\*|__)?開発モード(?:\*\*|__)?[ \t]*[:：]")
WORD = re.compile(r"(?<![A-Za-z0-9_-])(fast|careful)(?![A-Za-z0-9_-])", re.IGNORECASE)
COMMENT = re.compile(r"<!--.*?(?:-->|\Z)", re.DOTALL)
FENCE = re.compile(r"^[ \t]{0,3}(`{3,}|~{3,})")
VALUES = ("fast", "careful")


def declared(text: str) -> list[str]:
    """本文から宣言の値を、出てきた順に返す。fast / careful 以外の綴りは "?" にする。"""
    out: list[str] = []
    fence = ""
    text = COMMENT.sub(lambda m: "\n" * m.group(0).count("\n"), text)     # HTML コメントの中は宣言にしない
    for line in text.splitlines():
        m = FENCE.match(line)
        if m:
            mark = m.group(1)
            if not fence:
                fence = mark
            elif mark[0] == fence[0] and len(mark) >= len(fence):
                fence = ""
            continue
        if fence:
            continue
        m = LINE.match(line)
        if m:
            value = m.group(1).lower()
            # 値は 1 語で読む (fast-track・fast/careful は読めない値)。同じ行にもう一方の値が出てくる宣言
            # (「fast または careful」) も、どちらか決められないので読めない値にする
            others = {w.lower() for w in WORD.findall(m.group(2))} - {value}
            out.append(value if value in VALUES and not others else "?")
        elif DECL.match(line):
            out.append("?")     # 宣言の形で値が読めない (慎重・大胆など)。黙って捨てると、別のファイルの fast が通る
    return out


def read_head(path: str) -> str:
    try:
        if not os.path.isfile(path):
            return ""
        with open(path, "rb") as f:
            return f.read(MAX_BYTES).decode("utf-8-sig", errors="replace")     # 先頭の BOM を外す (外さないと 1 行目の宣言を読まない)
    except OSError:
        return ""


def project_dirs(cwd: str) -> list[str]:
    """cwd と、cwd から上へたどって最初に .git が見つかるディレクトリ (cwd と違うときだけ)。"""
    dirs = [cwd]
    cur = cwd
    for _ in range(MAX_PARENTS):
        if os.path.lexists(os.path.join(cur, ".git")):
            if cur != cwd:
                dirs.append(cur)
            break
        parent = os.path.dirname(cur)
        if parent == cur:
            break
        cur = parent
    return dirs


def resolve(cwd: str) -> tuple[str, str]:
    """(モード, 根拠の 1 句) を返す。"""
    found: list[tuple[str, str]] = []
    for d in project_dirs(cwd):
        for name in FILES:
            for value in declared(read_head(os.path.join(d, name))):
                found.append((value, name))
    if not found:
        return "careful", "宣言なし。careful として扱う"
    values = {v for v, _ in found}
    names = ", ".join(sorted({n for _, n in found}))
    if values == {"fast"}:
        return "fast", f"{names} の宣言"
    if values == {"careful"}:
        return "careful", f"{names} の宣言"
    if "?" in values:
        return "careful", f"{names} の宣言に、読めない値 (fast / careful 以外か、同じ行に両方) がある。careful として扱う"
    return "careful", f"{names} に fast と careful の両方がある。careful として扱う"


SHAPE = {
    "fast": (
        "- 実装の後ろにレビュー・直しの段を足さない (保存済みワークフロー `autonomous-dev:dev-fast`)。"
        "レビューは統合後に `autonomous-dev:review-sweep` で後追いする\n"
        "- 保存したデータを消す・書き換える変更、お金・認証が絡む変更のチケットだけは、レビューを入れる (`careful: true`)\n"
        "- 統合のたびに、未レビューのコミットの数を報告に入れる"
    ),
    "careful": (
        "- チケットごとに、実装 → レビュー → 直しをつなぐ (保存済みワークフロー `autonomous-dev:dev-careful`)。"
        "宣言が無いプロジェクトを fast にしない"
    ),
}

TABLE = """ワークフローの `agent()` には、段ごとに model と effort を書く (省略するとセッションの設定を継ぐ)。

| 段 | 指定 |
|---|---|
| 収集・数え上げ・整形 | `model: 'sonnet', effort: 'medium'` |
| 事実の調査・1 件の主張の反証 | `model: 'sonnet', effort: 'high'` |
| 実装 | `agentType: 'autonomous-dev:implementer'` |
| 欠陥の発見・判定・統合・設計の比較 | `model: 'opus', effort: 'high'` (高リスクの発見だけ `xhigh`) |"""


def render(mode: str, why: str) -> str:
    return (
        f"## 開発モード: {mode} ({why})\n\n"
        "複数のチケットをワークフローやサブエージェントで実装させる前に、この値に従う。"
        "会話で人がモードを言ったら、その言葉を優先する。\n\n"
        f"{SHAPE[mode]}\n"
        "- どちらのモードでも、統合の前の全テストと出力の前後比較は外さない\n\n"
        f"{TABLE}\n\n"
        "引数・手順・理由は Skill `autonomous-dev:pacing-dev-workflows` にある。実装を流す前に読み込む。\n"
    )


def main() -> None:
    mode, why = "careful", "判定できなかった。careful として扱う"
    try:
        raw = sys.stdin.buffer.read().decode("utf-8", errors="replace")
        payload = json.loads(raw) if raw.strip() else {}
        cwd = payload.get("cwd") if isinstance(payload, dict) else None
        if not isinstance(cwd, str) or not os.path.isabs(cwd):
            cwd = os.getcwd()
        mode, why = resolve(os.path.normpath(cwd))
    except Exception:  # noqa: BLE001 — hook はセッションの開始を妨げない
        pass
    try:
        sys.stdout.buffer.write(render(mode, why).encode("utf-8"))
    except Exception:  # noqa: BLE001
        pass


if __name__ == "__main__":
    main()
    sys.exit(0)
