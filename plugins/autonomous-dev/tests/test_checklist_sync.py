"""無人運転の必須要素 (正本) と、それを参照するファイルがずれていないことを確かめる。

正本は designing-autonomous-loops の references/unattended-run-checklist.md。
項目の ID (U<番号>) を、SKILL.md の見出しの表と、improving-relentlessly の
対応表 (charter-conformance.md) が同じ集合で持っていること。片方だけ更新すると落ちる。
"""
from __future__ import annotations

import pathlib
import re
import unittest

SKILLS = pathlib.Path(__file__).resolve().parent.parent / "skills"
CHECKLIST = SKILLS / "designing-autonomous-loops/references/unattended-run-checklist.md"
INDEX = SKILLS / "designing-autonomous-loops/SKILL.md"
CONFORMANCE = SKILLS / "improving-relentlessly/references/charter-conformance.md"

ITEM = re.compile(r"^- \[ \] `(U\d+)` \*\*", re.MULTILINE)
ROW = re.compile(r"^\| `(U\d+)` \|", re.MULTILINE)


def checklist_ids() -> list[str]:
    return ITEM.findall(CHECKLIST.read_text(encoding="utf-8"))


class ChecklistSync(unittest.TestCase):
    def test_checklist_ids_are_sequential_and_unique(self) -> None:
        ids = checklist_ids()
        self.assertGreaterEqual(len(ids), 14)
        self.assertEqual(ids, [f"U{i}" for i in range(1, len(ids) + 1)])

    def test_skill_index_lists_every_item(self) -> None:
        self.assertEqual(ROW.findall(INDEX.read_text(encoding="utf-8")), checklist_ids())

    def test_conformance_table_covers_every_item(self) -> None:
        self.assertEqual(ROW.findall(CONFORMANCE.read_text(encoding="utf-8")), checklist_ids())

    def test_item_names_match_the_checklist(self) -> None:
        """ID だけでなく項目名も、正本の太字 ((最重要) を除く) と同じであること。"""
        names = [re.sub(r" \(最重要\)$", "", n) for n in
                 re.findall(r"^- \[ \] `U\d+` \*\*(.+?)\*\*", CHECKLIST.read_text(encoding="utf-8"), re.MULTILINE)]
        for path in (INDEX, CONFORMANCE):
            with self.subTest(path=path.name):
                got = re.findall(r"^\| `U\d+` \| ([^|]+?) \|", path.read_text(encoding="utf-8"), re.MULTILINE)
                self.assertEqual(got, names)

    def test_conformance_rows_are_filled(self) -> None:
        text = CONFORMANCE.read_text(encoding="utf-8")
        for line in text.splitlines():
            if not ROW.match(line):
                continue
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            self.assertEqual(len(cells), 4, line)
            self.assertTrue(all(cells), line)


class PluginVariables(unittest.TestCase):
    """${CLAUDE_...} が展開されるのは SKILL.md の本文だけ。Read で読むファイルに書くと文字のまま届く。"""

    def test_no_plugin_variables_outside_skill_md(self) -> None:
        offenders = []
        for path in SKILLS.rglob("*.md"):
            if path.name == "SKILL.md":
                continue
            if "${CLAUDE_" in path.read_text(encoding="utf-8"):
                offenders.append(str(path.relative_to(SKILLS)))
        self.assertEqual(offenders, [])



class PluginRootPaths(unittest.TestCase):
    """SKILL.md の ${CLAUDE_PLUGIN_ROOT}/... は plugin 内の実在するファイルを指す。"""

    def test_plugin_root_paths_exist(self) -> None:
        root = SKILLS.parent
        found, missing = 0, []
        for path in SKILLS.rglob("SKILL.md"):
            for rel in re.findall(r"\$\{CLAUDE_PLUGIN_ROOT\}/([^`\s）)]+)", path.read_text(encoding="utf-8")):
                found += 1
                if not (root / rel).exists():
                    missing.append(f"{path.relative_to(SKILLS)}: {rel}")
        self.assertGreaterEqual(found, 2)
        self.assertEqual(missing, [])


if __name__ == "__main__":
    unittest.main()
