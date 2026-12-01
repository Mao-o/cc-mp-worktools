"""ワークフロー・hook・Skill の本文が指す名前が、plugin の実際の名前とずれていないことを確かめる。

plugin のエージェントとワークフローは `<plugin 名>:<名前>` で見える。素の名前で指すと、利用者やプロジェクトが
持つ同じ名前の別の定義を拾うか、見つからずに落ちる。片方だけ名前を変えると、ここが落ちる。
"""
from __future__ import annotations

import json
import pathlib
import re
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
PLUGIN = json.loads((ROOT / ".claude-plugin/plugin.json").read_text(encoding="utf-8"))["name"]
WORKFLOWS = sorted((ROOT / "workflows").glob("*.js"))


def frontmatter_name(path: pathlib.Path) -> str:
    m = re.search(r"^name:\s*(\S+)\s*$", path.read_text(encoding="utf-8").split("---")[1], re.MULTILINE)
    assert m, path
    return m.group(1)


AGENTS = {f"{PLUGIN}:{frontmatter_name(p)}" for p in (ROOT / "agents").glob("*.md")}


def workflow_names() -> set[str]:
    out = set()
    for p in WORKFLOWS:
        m = re.search(r"export const meta = \{\s*name: '([^']+)'", p.read_text(encoding="utf-8"))
        assert m, p
        out.add(f"{PLUGIN}:{m.group(1)}")
    return out


class NamesSync(unittest.TestCase):
    def test_agent_files_are_named_after_their_frontmatter(self) -> None:
        for p in (ROOT / "agents").glob("*.md"):
            self.assertEqual(frontmatter_name(p), p.stem)
        self.assertEqual(AGENTS, {f"{PLUGIN}:implementer", f"{PLUGIN}:reviewer"})

    def test_workflow_meta_name_matches_the_file(self) -> None:
        self.assertEqual(workflow_names(), {f"{PLUGIN}:{p.stem}" for p in WORKFLOWS})
        self.assertEqual(len(WORKFLOWS), 3)

    def test_workflows_use_only_this_plugins_agent_types(self) -> None:
        for p in WORKFLOWS:
            text = p.read_text(encoding="utf-8")
            consts = dict(re.findall(r"^const ([A-Z_]+) = '([^']+)'$", text, re.MULTILINE))
            used = re.findall(r"agentType:\s*([^,}\s]+)", text)
            self.assertTrue(used, p.name)
            for token in used:
                self.assertIn(token, consts, f"{p.name}: agentType は定数で指す ({token})")
                self.assertIn(consts[token], AGENTS, f"{p.name}: {token}")

    def test_hook_scripts_name_the_plugin_agent(self) -> None:
        for name in ("implementer_skill_gate.py", "collect_implementer_feedback.py"):
            m = re.search(r'^AGENT = "([^"]+)"$', (ROOT / "hooks" / name).read_text(encoding="utf-8"), re.MULTILINE)
            self.assertIsNotNone(m, name)
            self.assertEqual(m.group(1), f"{PLUGIN}:implementer", name)

    def test_hooks_json_points_at_existing_scripts_and_the_agent(self) -> None:
        hooks = json.loads((ROOT / "hooks/hooks.json").read_text(encoding="utf-8"))["hooks"]
        self.assertEqual(sorted(hooks), ["PreToolUse", "SessionStart", "SubagentStop"])
        for groups in hooks.values():
            for group in groups:
                for h in group["hooks"]:
                    m = re.search(r'\$\{CLAUDE_PLUGIN_ROOT\}/(hooks/[\w.]+)', h["command"])
                    self.assertIsNotNone(m, h["command"])
                    self.assertTrue((ROOT / m.group(1)).is_file(), m.group(1))
        self.assertNotIn("matcher", hooks["SessionStart"][0])       # compact・resume の後にも出し直す
        self.assertEqual(hooks["PreToolUse"][0]["matcher"], "Skill")
        self.assertEqual(hooks["SubagentStop"][0]["matcher"], f"^{PLUGIN}:implementer$")

    def test_documents_name_workflows_and_agents_with_the_plugin_prefix(self) -> None:
        """本文と hook の出力に出てくる `<plugin>:<名前>` が、実在する Skill・ワークフロー・エージェントであること。"""
        skills = {f"{PLUGIN}:{p.parent.name}" for p in (ROOT / "skills").glob("*/SKILL.md")}
        known = skills | workflow_names() | AGENTS
        files = [*ROOT.glob("skills/*/SKILL.md"), *ROOT.glob("agents/*.md"), ROOT / "hooks/dev_mode.py", ROOT / "README.md",
                 *WORKFLOWS]
        for p in files:
            for ref in re.findall(rf"{re.escape(PLUGIN)}:[a-z][a-z-]+", p.read_text(encoding="utf-8")):
                self.assertIn(ref, known, f"{p.relative_to(ROOT)}: {ref}")

    def test_pacing_skill_does_not_call_workflows_by_bare_name(self) -> None:
        text = (ROOT / "skills/pacing-dev-workflows/SKILL.md").read_text(encoding="utf-8").split("---", 2)[2]
        for bare in ("dev-fast", "dev-careful", "review-sweep"):
            self.assertEqual(re.findall(rf"(?<![:\w-]){bare}(?![\w-])", text), [], bare)


if __name__ == "__main__":
    unittest.main()
