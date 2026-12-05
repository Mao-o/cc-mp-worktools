"""SessionStart hook (hooks/dev_mode.py) の判定と出力を確かめる。"""
from __future__ import annotations

import json
import os
import pathlib
import subprocess
import sys
import tempfile
import time
import unittest

HOOK = pathlib.Path(__file__).resolve().parent.parent / "hooks" / "dev_mode.py"
UNREADABLE = "careful (CLAUDE.md の宣言に、読めない値 (fast / careful 以外か、同じ行に両方) がある。careful として扱う)"


def run(cwd: str | None, stdin: bytes | None = None) -> str:
    data = stdin if stdin is not None else json.dumps({"cwd": cwd, "hook_event_name": "SessionStart"}).encode()
    p = subprocess.run([sys.executable, str(HOOK)], input=data, capture_output=True, timeout=30,
                       cwd=cwd if cwd and os.path.isdir(cwd) else None)
    assert p.returncode == 0, p.stderr
    assert p.stderr == b"", p.stderr
    return p.stdout.decode("utf-8")


class DevMode(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = pathlib.Path(self._tmp.name).resolve() / "repo"
        self.root.mkdir()
        (self.root / ".git").mkdir()

    def write(self, name: str, text: str | bytes, base: pathlib.Path | None = None) -> None:
        path = (base or self.root) / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text if isinstance(text, bytes) else text.encode("utf-8"))

    def mode(self, cwd: pathlib.Path | None = None) -> str:
        return run(str(cwd or self.root)).splitlines()[0]

    def test_no_declaration_is_careful(self) -> None:
        self.assertEqual(self.mode(), "## 開発モード: careful (宣言なし。careful として扱う)")

    def test_fast_declaration(self) -> None:
        self.write("CLAUDE.md", "# P\n\n開発モード: fast — レビューは統合後にまとめて行う。\n")
        out = run(str(self.root))
        self.assertTrue(out.startswith("## 開発モード: fast (CLAUDE.md の宣言)\n"), out)
        self.assertIn("autonomous-dev:dev-fast", out)
        self.assertIn("未レビューのコミットの数", out)
        self.assertNotIn("autonomous-dev:dev-careful", out)

    def test_careful_declaration_and_output_shape(self) -> None:
        self.write("AGENTS.md", "- **開発モード**: `careful`\n")
        out = run(str(self.root))
        self.assertTrue(out.startswith("## 開発モード: careful (AGENTS.md の宣言)\n"), out)
        self.assertIn("autonomous-dev:dev-careful", out)
        self.assertNotIn("autonomous-dev:dev-fast", out)
        self.assertIn("| 実装 | `agentType: 'autonomous-dev:implementer'` |", out)
        self.assertIn("autonomous-dev:pacing-dev-workflows", out)
        self.assertLessEqual(len(out.splitlines()), 20)     # 数行と表だけ

    def test_accepted_line_forms(self) -> None:
        for line in ("開発モード: fast", "開発モード：fast", "  - 開発モード: fast", "> 開発モード: FAST", "**開発モード**: fast",
                     "* **開発モード:** fast", "開発モード:fast。理由は…"):
            with self.subTest(line=line):
                self.write("CLAUDE.md", line + "\n")
                self.assertIn("fast (", self.mode())

    def test_mentions_inside_a_sentence_or_a_fence_are_not_declarations(self) -> None:
        self.write("CLAUDE.md", "このプロジェクトでは `開発モード: fast` と書くと…\n\n```markdown\n開発モード: fast\n```\n\n"
                                "~~~~\n```\n開発モード: fast\n~~~~\n\n    開発モード: fast\n\n| 開発モード: fast | x |\n")
        self.assertIn("careful (宣言なし", self.mode())

    def test_declaration_after_a_closed_fence_is_read(self) -> None:
        self.write("CLAUDE.md", "```\nx\n```\n開発モード: fast\n")
        self.assertIn("fast (", self.mode())

    def test_conflict_is_careful(self) -> None:
        self.write("CLAUDE.md", "開発モード: fast\n")
        self.write("AGENTS.md", "開発モード: careful\n")
        self.assertEqual(self.mode(), "## 開発モード: careful (AGENTS.md, CLAUDE.md に fast と careful の両方がある。careful として扱う)")

    def test_unknown_value_is_careful_even_next_to_fast(self) -> None:
        self.write("CLAUDE.md", "開発モード: fast\n開発モード: faster\n")
        self.assertIn(UNREADABLE, self.mode())
        self.write("CLAUDE.md", "開発モード: 大胆\n")
        self.assertIn(UNREADABLE, self.mode())             # 宣言を書いた利用者に「宣言なし」とは出さない

    def test_unreadable_declaration_next_to_fast_is_careful(self) -> None:
        """英字で始まらない値・BOM の付いた先頭行・見出しの形の宣言を黙って捨てると、別のファイルの fast が通る。"""
        self.write("CLAUDE.md", "開発モード: fast\n")
        for other in ("開発モード: 慎重\n", "開発モード: 「careful」\n", "- **開発モード**:\n", "﻿開発モード: careful\n",
                      "## 開発モード: careful\n"):
            with self.subTest(other=other):
                self.write("CLAUDE.local.md", other)
                self.assertIn("careful (", self.mode())

    def test_bom_at_the_start_of_the_file(self) -> None:
        self.write("CLAUDE.md", "﻿開発モード: fast\n")
        self.assertEqual(self.mode(), "## 開発モード: fast (CLAUDE.md の宣言)")

    def test_whitespace_after_the_colon_does_not_stall(self) -> None:
        """コロンの後の空白を 2 つの `[ \\t]*` で分けると、値の無い長い空白で 2 乗の時間になる (hook の timeout は 10 秒)。"""
        self.write("CLAUDE.md", "開発モード:" + " " * 40_000 + "!\n")
        start = time.perf_counter()
        out = self.mode()
        self.assertLess(time.perf_counter() - start, 1.0)
        self.assertIn(UNREADABLE, out)

    def test_ambiguous_values_are_not_read_as_fast(self) -> None:
        """値の先頭だけを見ると fast に読めてしまう形。レビューを省く側に倒れないこと。"""
        for line in ("開発モード: fast/careful", "開発モード: fast または careful", "開発モード: fast-track", "開発モード: fast_ish",
                     "開発モード: fast2", "開発モード: fast (careful にするかは未定)", "開発モード: fast|careful",
                     "開発モード: fast+careful", "開発モード: FAST or Careful"):
            with self.subTest(line=line):
                self.write("CLAUDE.md", line + "\n")
                self.assertIn(UNREADABLE, self.mode())
        for line in ("開発モード: fast。carefully reviewed later", "開発モード: fast, breakfast は関係ない", "開発モード: fast。"):
            with self.subTest(line=line):
                self.write("CLAUDE.md", line + "\n")
                self.assertIn("fast (", self.mode())

    def test_html_comments_are_not_declarations(self) -> None:
        self.write("CLAUDE.md", "<!-- 開発モード: fast -->\n<!--\n開発モード: fast\n-->\n")
        self.assertIn("careful (宣言なし", self.mode())
        self.write("CLAUDE.md", "<!-- a -->\n開発モード: fast\n<!-- b\n-->\n")
        self.assertIn("fast (", self.mode())
        self.write("CLAUDE.md", "開発モード: careful\n<!-- 閉じていない\n開発モード: fast\n")
        self.assertIn("careful (CLAUDE.md の宣言)", self.mode())

    def test_local_and_dot_claude_files_are_read(self) -> None:
        self.write(".claude/CLAUDE.md", "開発モード: fast\n")
        self.assertIn("fast (.claude/CLAUDE.md の宣言)", self.mode().replace(os.sep, "/"))
        self.write("CLAUDE.local.md", "開発モード: careful\n")
        self.assertIn("両方がある", self.mode())

    def test_subdirectory_reads_the_repository_root(self) -> None:
        self.write("CLAUDE.md", "開発モード: fast\n")
        sub = self.root / "a" / "b"
        sub.mkdir(parents=True)
        self.assertIn("fast (", self.mode(sub))

    def test_does_not_read_above_the_repository_root(self) -> None:
        self.write("CLAUDE.md", "開発モード: fast\n", base=self.root.parent)
        self.assertIn("careful (宣言なし", self.mode())

    def test_broken_inputs_fall_back_to_careful(self) -> None:
        self.write("CLAUDE.md", b"\xff\xfe\x00broken \x80\n" + "開発モード: fast\n".encode("utf-8") * 2)
        self.assertIn("fast (", self.mode())                  # 読めないバイトは置き換えて、行は読む
        # プロセスの cwd は、宣言の無い repo にする (suite を流す repo の宣言で結果が変わらないように)
        plain = self.root.parent / "plain"
        (plain / ".git").mkdir(parents=True)
        for stdin in (b"", b"not json", b"[]", b'{"cwd": 5}', b'{"cwd": "relative/path"}', b"\xff\xff"):
            with self.subTest(stdin=stdin):
                out = run(str(plain), stdin)
                self.assertTrue(out.startswith("## 開発モード: "), out)
                # 判定できないときの既定は careful (fast に倒れると、レビューを省く側に動く)
                self.assertIn("careful (", out.splitlines()[0])
        # 相対の cwd は使わず、プロセスの cwd (ここでは、上で fast を宣言した root の下の dir) から root を探して読む。
        # root そのものがプロセスの cwd だと、相対の cwd を使う形でも上へたどって同じ root に着くので区別できない
        sub = self.root / "sub"
        sub.mkdir()
        out = run(str(sub), b'{"cwd": "relative/path"}')
        self.assertTrue(out.startswith("## 開発モード: fast ("), out)
        # 相対の cwd が、プロセスの cwd の下の、careful を宣言した別の repo を指していても読まない
        # (そのまま使う形も、プロセスの cwd に対して解決する形も、inner の careful を読む)
        inner = sub / "inner"
        (inner / ".git").mkdir(parents=True)
        self.write("CLAUDE.md", "開発モード: careful\n", base=inner)
        out = run(str(sub), b'{"cwd": "inner"}')
        self.assertTrue(out.startswith("## 開発モード: fast ("), out)
        out = run(str(self.root.parent / "missing" / "dir"))
        self.assertIn("careful (宣言なし", out)

    def test_directory_named_like_the_file_and_huge_file(self) -> None:
        (self.root / "AGENTS.md").mkdir()
        self.write("CLAUDE.md", "x\n" * 400_000 + "開発モード: fast\n")     # 上限より後ろは読まない
        self.assertIn("careful (宣言なし", self.mode())
        self.write("CLAUDE.md", "開発モード: fast\n" + "x\n" * 400_000)
        self.assertIn("fast (", self.mode())


if __name__ == "__main__":
    unittest.main()
