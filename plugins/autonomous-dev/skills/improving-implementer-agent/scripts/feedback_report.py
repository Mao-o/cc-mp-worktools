#!/usr/bin/env python3
"""implementer のフィードバック記録 (JSONL) を、改訂の判断に使える形にまとめて表示する。

- 記録: <データ置き場>/implementer-feedback/implementer.jsonl (plugin の SubagentStop hook が 1 実行 1 行で追記)
- 対応済みの台帳: <データ置き場>/implementer-feedback/marks.md と、同梱の ../references/revisions.md。
  どちらも `addressed:` / `dismissed:` で始まる行に書いた ID を対応済みとして一覧から外す (--all で含める)。
  ID は実行ごとの key (16 桁の hex) か、項目ごとの `<key>.<番号>`
- 出力は Markdown。読むだけで、どのファイルも書き換えない

使い方:
  python3 feedback_report.py --data <データ置き場>          # 未対応の項目をタグごとに
  python3 feedback_report.py --data <データ置き場> --all    # 対応済みも含める
  python3 feedback_report.py --log <path> --marks <path>    # 場所を直接指す
"""
from __future__ import annotations

import argparse
import collections
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SUBDIR = "implementer-feedback"
BUNDLED_REVISIONS = os.path.join(os.path.dirname(HERE), "references", "revisions.md")
KEY_RE = re.compile(r"\b[0-9a-f]{16}(?:\.\d+)?\b")
MARK_RE = re.compile(r"^\s*[-*]?\s*(addressed|dismissed)\s*:\s*(.*)$")


TEXT_FIELDS = ("key", "status", "rev", "model", "ts", "cwd", "agent_id")


def normalized(rec):
    """集計の鍵に使う欄を文字列か None に揃える (手で壊した行の list / dict で止まらないように)。"""
    out = dict(rec)
    for name in TEXT_FIELDS:
        value = out.get(name)
        if value is not None and not isinstance(value, str):
            out[name] = json.dumps(value, ensure_ascii=False)
    return out


def load_records(path):
    records, broken = [], 0
    if not os.path.exists(path):
        return records, broken
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                rec = json.loads(line)
            except ValueError:
                broken += 1
                continue
            if isinstance(rec, dict):
                records.append(normalized(rec))
            else:
                broken += 1
    return records, broken


def load_marks(path, marks=None):
    marks = {} if marks is None else marks
    if not path or not os.path.isfile(path):
        return marks
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            m = MARK_RE.match(line)
            if m:
                for key in KEY_RE.findall(m.group(2)):
                    marks[key] = m.group(1)
    return marks


def counter_line(counter):
    return ", ".join(f"{k or '(不明)'}={v}" for k, v in counter.most_common()) or "なし"


def items_of(record):
    items = record.get("items")
    return [i for i in items if isinstance(i, dict)] if isinstance(items, list) else []


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--data", help="plugin のデータ置き場 (記録と台帳の既定の場所を決める)")
    ap.add_argument("--log", help="記録の JSONL (既定: <data>/implementer-feedback/implementer.jsonl)")
    ap.add_argument("--marks", help="対応済みの台帳 (既定: <data>/implementer-feedback/marks.md)")
    ap.add_argument("--all", action="store_true", help="対応済み (addressed / dismissed) も表示する")
    args = ap.parse_args()

    data = args.data or ""
    if data and ("${" in data or not os.path.isabs(data)):
        print(f"--data が絶対パスではない: {data}", file=sys.stderr)
        return 2
    log = args.log or (os.path.join(data, SUBDIR, "implementer.jsonl") if data else "")
    marks_path = args.marks or (os.path.join(data, SUBDIR, "marks.md") if data else "")
    if not log:
        print("--data か --log を渡す", file=sys.stderr)
        return 2
    args.log, args.revisions = log, marks_path or "(なし)"

    records, broken = load_records(args.log)
    marks = load_marks(marks_path, load_marks(BUNDLED_REVISIONS))

    print("# implementer フィードバックの集計\n")
    print(f"- 記録: {args.log} ({len(records)} 実行, 壊れた行 {broken})")
    print(f"- 対応済みの台帳: {args.revisions} と同梱の改訂履歴 (対応済みの ID {len(marks)} 件)")
    if not records:
        print("\n記録がまだ無い。")
        return 0

    print(f"- status: {counter_line(collections.Counter(r.get('status') for r in records))}")
    print(f"- rev: {counter_line(collections.Counter(str(r.get('rev')) for r in records))}")
    print(f"- model: {counter_line(collections.Counter(r.get('model') for r in records))}")

    missing = [r for r in records if r.get("status") == "missing_section" and r.get("key") not in marks]
    if missing:
        print(f"\n## 見出しが無かった実行 ({len(missing)} 件)\n")
        print("報告に「implementer へのフィードバック」節が無かった。brief の報告形式に押し出されたか、定義の指示が弱い。")
        for r in missing:
            print(f"- {r.get('key')} {r.get('ts')} rev={r.get('rev')} model={r.get('model')} cwd={r.get('cwd')}")

    by_tag = collections.defaultdict(list)
    for r in records:
        if r.get("status") != "ok":
            continue
        state = marks.get(r.get("key"))
        for n, item in enumerate(items_of(r), 1):
            item_id = f"{r.get('key')}.{n}"
            item_state = state or marks.get(item_id)
            if item_state and not args.all:
                continue
            tag = item.get("tag")
            by_tag[tag if isinstance(tag, str) and tag else "(タグなし)"].append((r, item, item_id, item_state))

    print("\n## 項目 (タグごと)\n")
    if not by_tag:
        print("未対応の項目は無い。")
        return 0
    for tag, rows in sorted(by_tag.items(), key=lambda kv: -len(kv[1])):
        runs = len({r.get("agent_id") for r, _, _, _ in rows})
        print(f"### [{tag}] {len(rows)} 件 / {runs} 実行\n")
        for r, item, item_id, state in rows:
            flag = f" ({state})" if state else ""
            print(f"- {item_id}{flag} {r.get('ts')} rev={r.get('rev')} model={r.get('model')}")
            print(f"  - {item.get('text')}")
            print(f"  - cwd: {r.get('cwd')}")
        print()
    return 0


if __name__ == "__main__":
    sys.exit(main())
