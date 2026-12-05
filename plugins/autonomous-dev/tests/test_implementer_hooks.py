"""implementer まわりの hook (Skill の制限・フィードバックの記録) と集計スクリプトを確かめる。"""
from __future__ import annotations

import json
import os
import pathlib
import subprocess
import sys
import tempfile
import time
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
GATE = ROOT / "hooks" / "implementer_skill_gate.py"
COLLECT = ROOT / "hooks" / "collect_implementer_feedback.py"
REPORT = ROOT / "skills" / "improving-implementer-agent" / "scripts" / "feedback_report.py"
AGENT = "autonomous-dev:implementer"
HEADING = "## implementer へのフィードバック"


def run(script: pathlib.Path, stdin: bytes, *argv: str, env: dict | None = None) -> subprocess.CompletedProcess:
    full = {k: v for k, v in os.environ.items() if k != "IMPLEMENTER_FEEDBACK_LOG"}
    full.update(env or {})
    return subprocess.run([sys.executable, str(script), *argv], input=stdin, capture_output=True, timeout=30, env=full)


class SkillGate(unittest.TestCase):
    def decide(self, payload: object) -> dict | None:
        p = run(GATE, payload if isinstance(payload, bytes) else json.dumps(payload).encode())
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(p.stderr, b"")
        return json.loads(p.stdout) if p.stdout.strip() else None

    def test_other_callers_are_never_judged(self) -> None:
        for agent_type in (None, "", "implementer", "autonomous-dev:reviewer", "other:implementer", "general-purpose", 5):
            payload = {"tool_name": "Skill", "tool_input": {"skill": "anything"}}
            if agent_type is not None:
                payload["agent_type"] = agent_type
            with self.subTest(agent_type=agent_type):
                self.assertIsNone(self.decide(payload))

    def test_implementer_may_call_the_allowed_skills(self) -> None:
        for skill in ("llms-docs:researching-claude-docs", "/llms-docs:researching-library-docs",
                      " llms-docs:researching-cloudflare-docs "):
            with self.subTest(skill=skill):
                self.assertIsNone(self.decide({"agent_type": AGENT, "tool_input": {"skill": skill}}))

    def test_implementer_is_denied_other_skills(self) -> None:
        for skill in ("autonomous-dev:pacing-dev-workflows", "researching-claude-docs", "other:researching-claude-docs",
                      "llms-docs:researching-claude-docs-x", "", None, 5, ["llms-docs:researching-claude-docs"]):
            with self.subTest(skill=skill):
                out = self.decide({"agent_type": AGENT, "tool_input": {"skill": skill}})
                self.assertEqual(out["hookSpecificOutput"]["permissionDecision"], "deny")
                self.assertEqual(out["hookSpecificOutput"]["hookEventName"], "PreToolUse")
        for tool_input in (None, "x", []):
            self.assertEqual(self.decide({"agent_type": AGENT, "tool_input": tool_input})["hookSpecificOutput"]["permissionDecision"], "deny")

    def test_reason_does_not_echo_raw_control_characters(self) -> None:
        out = self.decide({"agent_type": AGENT, "tool_input": {"skill": "x\n\x1b[31m" + "y" * 500}})
        reason = out["hookSpecificOutput"]["permissionDecisionReason"]
        self.assertNotIn("\x1b", reason)
        self.assertNotIn("\n", reason)
        self.assertLess(len(reason), 400)

    def test_broken_input_does_not_block(self) -> None:
        for raw in (b"", b"not json", b"[]", b"\xff\xfe", b'"x"'):
            with self.subTest(raw=raw):
                self.assertIsNone(self.decide(raw))


class Collector(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = pathlib.Path(self._tmp.name).resolve()
        self.data = self.tmp / "data"
        self.log = self.data / "implementer-feedback" / "implementer.jsonl"

    def transcript(self, *blocks: dict, name: str = "t.jsonl") -> str:
        path = self.tmp / name
        lines = ["not json", json.dumps([1]), json.dumps({"type": "assistant", "message": "x"})]
        for b in blocks:
            lines.append(json.dumps({"type": "assistant", "message": {"model": "m-1", "content": [b]}}))
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        return str(path)

    def collect(self, payload: object, *argv: str, env: dict | None = None) -> list[dict]:
        args = argv or ("--data", str(self.data))
        p = run(COLLECT, payload if isinstance(payload, bytes) else json.dumps(payload).encode(), *args, env=env)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual((p.stdout, p.stderr), (b"", b""))
        if not self.log.exists():
            return []
        return [json.loads(line) for line in self.log.read_text(encoding="utf-8").splitlines()]

    def payload(self, **over: object) -> dict:
        base = {"agent_type": AGENT, "agent_id": "a1", "session_id": "s1", "cwd": "/w", "hook_event_name": "SubagentStop"}
        base.update(over)
        return base

    def test_structured_output_report_is_recorded(self) -> None:
        """schema つきの実行は報告が StructuredOutput に入る。ここを読まないと、ワークフローの実行が全部 no_report になる。"""
        t = self.transcript({"type": "tool_use", "name": "StructuredOutput", "input": {
            "status": "done", "commits": ["abc"], "report": f"## 結果\n完了\n{HEADING}\n- [道具] grep が無い\n- [依頼] テストの打ち方が無い\n"}})
        rows = self.collect(self.payload(agent_transcript_path=t))
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["status"], "ok")
        self.assertEqual(rows[0]["items"], [{"tag": "道具", "text": "grep が無い"}, {"tag": "依頼", "text": "テストの打ち方が無い"}])
        self.assertEqual((rows[0]["model"], rows[0]["source"], rows[0]["agent_id"]), ("m-1", "transcript", "a1"))
        self.assertRegex(rows[0]["rev"], r"^\d+$")

    def test_structured_output_without_a_report_field(self) -> None:
        t = self.transcript({"type": "tool_use", "name": "StructuredOutput", "input": {"summary": f"{HEADING}\n- なし", "n": 1}})
        self.assertEqual(self.collect(self.payload(agent_transcript_path=t))[0]["status"], "none")

    def test_handback_and_the_last_report_wins(self) -> None:
        t = self.transcript(
            {"type": "tool_use", "name": "SubagentHandback", "input": {"message": f"{HEADING}\n- [その他] 古い"}},
            {"type": "tool_use", "name": "Bash", "input": {"command": f"echo '{HEADING}'"}},
            {"type": "tool_use", "name": "SubagentHandback", "input": {"message": f"10. implementer へのフィードバック\n- [定義] 新しい\n11. 次\n- x"}})
        rows = self.collect(self.payload(agent_transcript_path=t))
        self.assertEqual(rows[0]["items"], [{"tag": "定義", "text": "新しい"}])

    def test_last_assistant_message_and_missing_section(self) -> None:
        rows = self.collect(self.payload(last_assistant_message="報告だけ", agent_transcript_path=self.transcript()))
        self.assertEqual((rows[0]["status"], rows[0]["source"]), ("missing_section", "last_assistant_message"))

    def test_no_report(self) -> None:
        rows = self.collect(self.payload(agent_transcript_path=self.transcript()))
        self.assertEqual(rows[0]["status"], "no_report")
        self.assertEqual(self.collect(self.payload(agent_id="a2")), rows)      # transcript も無ければ記録しない

    def test_same_run_is_recorded_once(self) -> None:
        t = self.transcript({"type": "tool_use", "name": "StructuredOutput", "input": {"report": f"{HEADING}\n- [道具] x"}})
        self.collect(self.payload(agent_transcript_path=t))
        self.assertEqual(len(self.collect(self.payload(agent_transcript_path=t))), 1)
        self.assertEqual(len(self.collect(self.payload(agent_transcript_path=t, agent_id="a2"))), 2)

    def test_a_broken_line_in_the_log_does_not_stop_recording(self) -> None:
        """記録に UTF-8 として読めない行 (書き込みの途中で切れた行など) が 1 つあっても、以後の記録が止まらない。"""
        t = self.transcript({"type": "tool_use", "name": "StructuredOutput", "input": {"report": f"{HEADING}\n- [道具] x"}})
        self.collect(self.payload(agent_transcript_path=t))
        with open(self.log, "ab") as f:
            f.write(b'{"key": "0000000000000000", "raw": "\xe3\x83\n')
        before = self.log.read_bytes().count(b"\n")
        for agent_id in ("a2", "a3"):
            with self.subTest(agent_id=agent_id):
                p = run(COLLECT, json.dumps(self.payload(agent_transcript_path=t, agent_id=agent_id)).encode(), "--data", str(self.data))
                self.assertEqual((p.returncode, p.stdout, p.stderr), (0, b"", b""))
        self.assertEqual(self.log.read_bytes().count(b"\n"), before + 2)

    def test_lone_surrogate_in_the_report_is_recorded(self) -> None:
        """transcript の JSON の孤立したサロゲートの escape (`\\ud83d`) で、その 1 件が落ちない。"""
        t = self.transcript({"type": "tool_use", "name": "StructuredOutput", "input": {"report": f"{HEADING}\n- [道具] a\ud83db"}})
        self.assertIn("\\ud83d", pathlib.Path(t).read_text(encoding="utf-8"))
        rows = self.collect(self.payload(agent_transcript_path=t))
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["status"], "ok")
        self.assertEqual(len(rows[0]["items"]), 1)
        self.assertEqual(rows[0]["items"][0]["tag"], "道具")

    def test_heading_forms_with_surrounding_whitespace(self) -> None:
        forms = ("## implementer へのフィードバック", "  ## implementer へのフィードバック  ", " \t### implementer へのフィードバック\t",
                 "10. implementer へのフィードバック", "   **implementer へのフィードバック**：  ", "#implementer へのフィードバック:")
        for i, heading in enumerate(forms):
            with self.subTest(heading=heading):
                t = self.transcript({"type": "tool_use", "name": "StructuredOutput", "input": {"report": f"結果\n{heading}\n- [道具] x{i}"}})
                rows = self.collect(self.payload(agent_transcript_path=t, agent_id=f"h{i}"))
                self.assertEqual(len(rows), i + 1)
                self.assertEqual((rows[-1]["status"], rows[-1]["items"]), ("ok", [{"tag": "道具", "text": f"x{i}"}]))

    def test_whitespace_only_line_in_the_report_does_not_stall(self) -> None:
        """見出しの正規表現に `\\s*` が隣り合うと、空白だけの長い行と、見出しの語の後ろに長い空白が続く行で 3 乗の時間になる
        (hook の timeout は 10 秒)。"""
        report = "結果\n" + " " * 3000 + "\nimplementer へのフィードバック" + " " * 1500 + f"x\n{HEADING}\n- [道具] x"
        t = self.transcript({"type": "tool_use", "name": "StructuredOutput", "input": {"report": report}})
        start = time.perf_counter()
        rows = self.collect(self.payload(agent_transcript_path=t))
        self.assertLess(time.perf_counter() - start, 1.0)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["items"], [{"tag": "道具", "text": "x"}])

    def test_other_agents_are_not_recorded(self) -> None:
        t = self.transcript({"type": "tool_use", "name": "StructuredOutput", "input": {"report": f"{HEADING}\n- [道具] x"}})
        for agent_type in ("implementer", "autonomous-dev:reviewer", "x:autonomous-dev:implementer", None, 3):
            with self.subTest(agent_type=agent_type):
                self.assertEqual(self.collect(self.payload(agent_type=agent_type, agent_transcript_path=t)), [])

    def test_nothing_is_written_without_a_usable_data_dir(self) -> None:
        t = self.transcript({"type": "tool_use", "name": "StructuredOutput", "input": {"report": f"{HEADING}\n- [道具] x"}})
        cwd = os.getcwd()
        os.chdir(self.tmp)
        self.addCleanup(os.chdir, cwd)
        # 置換されなかった ${...} は、絶対パスの形でも使わない (相対パスの形だと、絶対パスの検査でも弾かれて区別できない)
        unexpanded = f"{self.tmp}/${{CLAUDE_PLUGIN_DATA}}"
        for argv in (("--other",), ("--data",), ("--data", ""), ("--data", unexpanded), ("--data", "relative")):
            with self.subTest(argv=argv):
                self.collect(self.payload(agent_transcript_path=t), *argv)
        self.assertEqual(sorted(p.name for p in self.tmp.iterdir()), ["t.jsonl"])

    def test_broken_input_is_ignored(self) -> None:
        for raw in (b"", b"not json", b"[]", b"\xff"):
            self.assertEqual(self.collect(raw), [])
        self.assertEqual(self.collect(self.payload(agent_transcript_path=5, agent_id=None, last_assistant_message=7)), [])

    def test_env_override_and_report(self) -> None:
        other = self.tmp / "o" / "log.jsonl"
        t = self.transcript({"type": "tool_use", "name": "StructuredOutput", "input": {"report": f"{HEADING}\n- [道具] a\n- [権限] b"}})
        self.collect(self.payload(agent_transcript_path=t), env={"IMPLEMENTER_FEEDBACK_LOG": str(other)})
        self.assertFalse(self.log.exists())
        key = json.loads(other.read_text(encoding="utf-8"))["key"]
        odd = [{"status": "ok", "items": "x", "key": "k"}, {"status": ["ok"], "key": {"a": 1}, "rev": [2], "model": {}, "items": [{"tag": ["t"], "text": 1}]},
               {"status": "missing_section", "key": ["k"], "ts": {}, "cwd": []}, {"status": "ok", "key": "kk", "agent_id": [1], "items": [{"tag": {}, "text": "t"}, 5]}]
        other.write_text(other.read_text(encoding="utf-8") + "broken\n[1]\n" + "".join(json.dumps(o) + "\n" for o in odd), encoding="utf-8")
        marks = self.tmp / "marks.md"
        marks.write_text(f"- addressed: {key}.1 — 起票済み\n", encoding="utf-8")
        p = run(REPORT, b"", "--log", str(other), "--marks", str(marks))
        self.assertEqual(p.returncode, 0, p.stderr)
        out = p.stdout.decode("utf-8")
        self.assertEqual(p.stderr, b"")
        self.assertIn("壊れた行 2", out)
        self.assertIn("### [(タグなし)] 1 件 / 1 実行", out)
        self.assertNotIn(f"{key}.1", out)
        self.assertIn(f"- {key}.2 ", out)
        self.assertIn(f"{key}.1 (addressed)", run(REPORT, b"", "--log", str(other), "--marks", str(marks), "--all").stdout.decode("utf-8"))

    def test_report_with_data_dir(self) -> None:
        t = self.transcript({"type": "tool_use", "name": "StructuredOutput", "input": {"report": f"{HEADING}\n- [道具] a"}})
        self.collect(self.payload(agent_transcript_path=t))
        p = run(REPORT, b"", "--data", str(self.data))
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("### [道具] 1 件 / 1 実行", p.stdout.decode("utf-8"))
        self.assertIn("記録がまだ無い", run(REPORT, b"", "--data", str(self.tmp / "none")).stdout.decode("utf-8"))
        for argv in ((), ("--data", f"{self.tmp}/${{CLAUDE_PLUGIN_DATA}}"), ("--data", "relative")):
            self.assertEqual(run(REPORT, b"", *argv).returncode, 2, argv)


if __name__ == "__main__":
    unittest.main()
