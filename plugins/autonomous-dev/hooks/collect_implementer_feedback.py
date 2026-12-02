#!/usr/bin/env python3
"""SubagentStop hook: この plugin の implementer サブエージェントの報告から「implementer へのフィードバック」節を
抜き出し、1 回の実行につき 1 行の JSON として追記する。

登録: hooks/hooks.json の SubagentStop (matcher は implementer の種類名)。データ置き場は `--data` で受け取る
定義: agents/implementer.md
使い道: Skill improving-implementer-agent (溜まった記録から定義の改訂案を作る)

報告の取り出し方 (agent_transcript_path の中で最後に現れたものを使う):
- 構造化出力 (schema) つきで呼ばれた実行は、報告が StructuredOutput ツールの input に入る。`report` があればそれを、
  無ければ input の文字列の値をつないだものを読む
- auto mode では、報告は SubagentHandback ツールの input.message で渡る
- どちらも無ければ、hook 入力の last_assistant_message を使う
- 失敗しても必ず exit 0。stdout には何も書かない (サブエージェントの停止を妨げない)

書くのは `<データ置き場>/implementer-feedback/implementer.jsonl` だけ。外へは送らない。
出力先は環境変数 IMPLEMENTER_FEEDBACK_LOG で差し替えられる (テスト用)。
"""
from __future__ import annotations

import datetime
import hashlib
import json
import os
import re
import sys

try:
    import fcntl
except ImportError:  # Windows には無い。排他なしで追記する
    fcntl = None

AGENT = "autonomous-dev:implementer"
SUBDIR = "implementer-feedback"
LOG_NAME = "implementer.jsonl"
DEFINITION = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "agents", "implementer.md")
REPORT_TOOLS = ("SubagentHandback", "StructuredOutput")
# 見出しは `## implementer へのフィードバック` が正。brief の番号つき形式に押されて
# `10. implementer へのフィードバック` や `**…**` で書かれた場合も拾う。
# 行の前後の空白は strip してから当てる。`\s*` を隣り合わせると、空白だけの長い行で 3 乗の時間になる
HEADING_RE = re.compile(
    r"^(?:(#{1,6})\s*)?(?:\d+[.)]\s*)?(?:\*\*\s*)?implementer\s*へのフィードバック(?:\s*\*\*)?(?:\s*[:：])?$"
)
ANY_HEADING_RE = re.compile(r"^\s*(#{1,6})\s+\S")
NUMBERED_SECTION_RE = re.compile(r"^\d+[.)]\s+\S")
ITEM_RE = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+(.*)$")
TAG_RE = re.compile(r"^\[([^\]]+)\]\s*(.*)$")
NONE_WORDS = {"なし", "無し", "特になし", "none", "n/a", "-"}
RAW_LIMIT = 4000


def tool_report(name, tool_input):
    """報告を運ぶツール呼び出しの input から、報告の本文を取り出す。無ければ None。"""
    if not isinstance(tool_input, dict):
        return None
    if name == "SubagentHandback":
        text = tool_input.get("message")
    else:
        text = tool_input.get("report")
        if not isinstance(text, str) or not text.strip():
            text = "\n\n".join(v for v in tool_input.values() if isinstance(v, str))
    return text if isinstance(text, str) and text.strip() else None


def report_from_transcript(path):
    """agent transcript から、最後に現れた報告の本文と、最後に使われた model を返す。"""
    message, model = None, None
    if not isinstance(path, str) or not path or not os.path.isfile(path):
        return message, model
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            try:
                rec = json.loads(line)
            except ValueError:
                continue
            if not isinstance(rec, dict) or rec.get("type") != "assistant":
                continue
            msg = rec.get("message")
            if not isinstance(msg, dict):
                continue
            if isinstance(msg.get("model"), str):
                model = msg["model"]
            content = msg.get("content")
            if not isinstance(content, list):
                continue
            for block in content:
                if isinstance(block, dict) and block.get("type") == "tool_use" and block.get("name") in REPORT_TOOLS:
                    text = tool_report(block.get("name"), block.get("input"))
                    if text:
                        message = text
    return message, model


def extract_section(text):
    """最後に現れた見出しの節を返す。見出しが無ければ None。"""
    lines = text.splitlines()
    start, level = None, None
    for i, line in enumerate(lines):
        m = HEADING_RE.match(line.strip())
        if m:
            start, level = i, (len(m.group(1)) if m.group(1) else None)
    if start is None:
        return None
    body = []
    for line in lines[start + 1 :]:
        m = ANY_HEADING_RE.match(line)
        if m and (level is None or len(m.group(1)) <= level):
            break
        if level is None and NUMBERED_SECTION_RE.match(line):
            break  # 番号つき形式の次の節
        body.append(line)
    return "\n".join(body).strip()


def parse_items(section):
    items = []
    for line in section.splitlines():
        m = ITEM_RE.match(line)
        if not m:
            continue
        text = m.group(1).strip()
        if not text or text.lower() in NONE_WORDS:
            continue
        t = TAG_RE.match(text)
        if t:
            items.append({"tag": t.group(1).strip(), "text": t.group(2).strip()})
        else:
            items.append({"tag": "", "text": text})
    return items


def definition_rev():
    try:
        with open(DEFINITION, encoding="utf-8") as f:
            for line in f:
                m = re.match(r"^#\s*rev:\s*(\S+)", line)
                if m:
                    return m.group(1)
    except OSError:
        pass
    return None


def build_record(payload):
    if not isinstance(payload, dict) or payload.get("agent_type") != AGENT:
        return None
    agent_id = str(payload.get("agent_id") or "")
    handback, model = report_from_transcript(payload.get("agent_transcript_path"))
    last = payload.get("last_assistant_message")
    if handback:
        report, source = handback, "transcript"
    elif isinstance(last, str) and last.strip():
        report, source = last, "last_assistant_message"
    else:
        report, source = "", "none"

    if not report:
        status, section, items = "no_report", "", []
    else:
        section = extract_section(report)
        if section is None:
            status, section, items = "missing_section", "", []
        else:
            items = parse_items(section)
            status = "ok" if items else "none"

    key_src = f"{agent_id}\n{status}\n{section}"
    return {
        "ts": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
        # transcript の JSON に孤立したサロゲートの escape があっても、その 1 件を落とさない
        "key": hashlib.sha1(key_src.encode("utf-8", "replace")).hexdigest()[:16],
        "status": status,
        "items": items,
        "raw": section[:RAW_LIMIT],
        "source": source,
        "agent_id": agent_id,
        "session_id": str(payload.get("session_id") or ""),
        "cwd": str(payload.get("cwd") or ""),
        "model": model,
        "rev": definition_rev(),
    }


def append(record, path):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    # 既存の行に UTF-8 として読めない行 (書き込みの途中で切れた行など) があっても、以後の記録を止めない。
    # strict のままだと毎回同じ行で例外になり、main() が握るので記録が黙って全部止まる
    with open(path, "a+", encoding="utf-8", errors="replace") as f:
        if fcntl is not None:
            fcntl.flock(f, fcntl.LOCK_EX)
        try:
            f.seek(0)
            for line in f:
                if f'"key": "{record["key"]}"' in line:
                    return False  # 同じ実行の同じ報告 (再発火) は記録しない
            f.seek(0, os.SEEK_END)
            f.write(json.dumps(record, ensure_ascii=False) + "\n")
            return True
        finally:
            if fcntl is not None:
                fcntl.flock(f, fcntl.LOCK_UN)


def log_path(argv):
    """追記先を返す。データ置き場が渡されていない (置換されていない文字のまま、を含む) ときは None。"""
    override = os.environ.get("IMPLEMENTER_FEEDBACK_LOG")
    if override:
        return override
    data = ""
    if "--data" in argv and argv.index("--data") + 1 < len(argv):
        data = argv[argv.index("--data") + 1]
    if not data or "${" in data or not os.path.isabs(data):
        return None
    return os.path.join(data, SUBDIR, LOG_NAME)


def main():
    try:
        path = log_path(sys.argv[1:])
        if path is None:
            return
        payload = json.loads(sys.stdin.buffer.read().decode("utf-8", errors="replace") or "{}")
        record = build_record(payload)
        if record is None:
            return
        transcript = payload.get("agent_transcript_path")
        if record["status"] == "no_report" and not (isinstance(transcript, str) and transcript):
            return
        append(record, path)
    except Exception:  # noqa: BLE001 — hook は停止を妨げない
        pass


if __name__ == "__main__":
    main()
    sys.exit(0)
