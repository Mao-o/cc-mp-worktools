"""同梱 skill の形: name とディレクトリの一致、参照先の実在、allowed-tools が指すスクリプトの実在。

スクリプトを rename・削除したときに、skill の手順や付与だけが古いまま残るのを落とす。
"""
from __future__ import annotations

import re
import unittest
from pathlib import Path

_PLUGIN_ROOT = Path(__file__).resolve().parent.parent.parent
_SKILLS = sorted((_PLUGIN_ROOT / "skills").glob("*/SKILL.md"))
_SCRIPT_REF = re.compile(r'\$\{CLAUDE_PLUGIN_ROOT\}/(scripts/[A-Za-z0-9_./-]+)')
_LINK = re.compile(r"\]\(([^)#\s]+)\)")


def _frontmatter(text: str) -> dict[str, str]:
    lines = text.splitlines()
    assert lines[0] == "---", "frontmatter が無い"
    end = lines.index("---", 1)
    out: dict[str, str] = {}
    key = None
    for line in lines[1:end]:
        m = re.match(r"^([a-z-]+):\s*(.*)$", line)
        if m:
            key = m.group(1)
            out[key] = m.group(2)
        elif key:
            out[key] += "\n" + line.strip()
    return out


class SkillShapeTest(unittest.TestCase):
    def test_skills_exist(self):
        self.assertEqual(len(_SKILLS), 6, [p.parent.name for p in _SKILLS])

    def test_name_matches_directory_and_description_shape(self):
        for path in _SKILLS:
            with self.subTest(skill=path.parent.name):
                fm = _frontmatter(path.read_text(encoding="utf-8"))
                self.assertEqual(fm["name"], path.parent.name)
                self.assertLessEqual(len(fm["name"]), 64)
                desc = fm["description"].lstrip("|").strip()
                self.assertLessEqual(len(desc), 1024)
                self.assertIn("Use when:", desc)
                self.assertIn("Triggers:", desc)
                self.assertLessEqual(len(path.read_text(encoding="utf-8").splitlines()), 500)

    def test_referenced_scripts_exist(self):
        for path in _SKILLS:
            text = path.read_text(encoding="utf-8")
            for rel in _SCRIPT_REF.findall(text):
                with self.subTest(skill=path.parent.name, script=rel):
                    self.assertTrue((_PLUGIN_ROOT / rel).is_file(), rel)

    def test_allowed_tools_bash_grants_are_exact_and_argless(self):
        for path in _SKILLS:
            fm = _frontmatter(path.read_text(encoding="utf-8"))
            for grant in re.findall(r"Bash\(([^)]*)\)", fm.get("allowed-tools", "")):
                with self.subTest(skill=path.parent.name, grant=grant):
                    self.assertNotIn("*", grant)
                    # 付与は引数なしの読み取り系スクリプトだけ (書き込む new_* は確認を挟む)
                    self.assertRegex(grant, r'^python3 "\$\{CLAUDE_PLUGIN_ROOT\}/scripts/(validate_all|list_plugins|probe_cli_spec)\.py"$')

    def test_relative_links_resolve(self):
        for path in _SKILLS:
            for md in [path, *sorted((path.parent / "references").glob("*.md"))]:
                for link in _LINK.findall(md.read_text(encoding="utf-8")):
                    if link.startswith(("http://", "https://")):
                        continue
                    with self.subTest(file=str(md.relative_to(_PLUGIN_ROOT)), link=link):
                        self.assertTrue((md.parent / link).is_file(), link)


if __name__ == "__main__":
    unittest.main()
