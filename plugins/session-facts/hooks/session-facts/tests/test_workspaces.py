"""joa.2: workspace-aware detection, header line, subtree manifest scoping,
per-workspace commands. Fixtures mirror the dify (api/ + web/) and pnpm
workspace (apps/web) shapes from the audit."""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

import _testutil  # noqa: F401  (sys.path 整備)

from cli import summarize_repo
from core.context import AnalysisConfig


def _write(root: Path, files: dict) -> None:
    for rel, content in files.items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content if isinstance(content, str) else json.dumps(content))


DIFY_LIKE = {
    "README.md": "Dify-like is an open-source platform for building things.\n",
    "Makefile": "lint:\n\techo lint\n",
    "api/pyproject.toml": "[project]\nname = \"api\"\ndependencies = [\"fastapi>=0.110\", \"pytest\"]\n",
    "api/uv.lock": "",
    "api/app.py": "app = 1\n",
    "api/tests/test_app.py": "def test_x(): pass\n",
    "web/package.json": {"name": "web", "scripts": {"dev": "next dev", "test": "vitest"},
                          "dependencies": {"next": "15.0.0", "react": "19.0.0"},
                          "devDependencies": {"typescript": "5.0.0"}},
    "web/pnpm-lock.yaml": "",
    "web/next.config.ts": "export default {}\n",
    "web/.env.example": "NEXT_PUBLIC_API=\n",
    "web/app/page.tsx": "export default () => null\n",
    "web/tsconfig.json": "{}",
}


class WorkspaceDetectionTest(unittest.TestCase):
    def _run(self, files, cwd=None):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write(root, files)
            return summarize_repo(root, AnalysisConfig(), is_git=False, cwd=(root / cwd) if cwd else None)

    def test_stack_and_deps_come_from_workspace_manifests(self):
        out = self._run(DIFY_LIKE)
        header = out.split("\n\n")[0]
        for tag in ("python", "uv", "fastapi", "node", "typescript", "nextjs", "react", "monorepo"):
            self.assertIn(tag, header, header)
        self.assertIn("major_dependencies:", header)
        self.assertIn("next@15", header)
        self.assertIn("fastapi@0.110", header)

    def test_header_lists_workspaces_with_pm_and_tags(self):
        out = self._run(DIFY_LIKE)
        self.assertIn("- workspaces: api (uv: python, fastapi), web (pnpm: node, nextjs, react, typescript)", out)

    def test_env_keys_and_nextjs_facts_read_the_workspace(self):
        out = self._run(DIFY_LIKE)
        self.assertIn("- NEXT_PUBLIC_API", out)
        self.assertIn("- app_dir: web/", out)
        self.assertIn("- config_file: web/next.config.ts", out)

    def test_workspace_commands_are_suggested_from_the_root(self):
        out = self._run(DIFY_LIKE)
        self.assertIn("- cd api && uv run pytest", out)
        self.assertIn("- cd web && pnpm test", out)
        self.assertIn("- cd web && pnpm dev", out)

    def test_subtree_mode_scopes_manifests_to_the_workspace(self):
        out = self._run(DIFY_LIKE, cwd="web")
        self.assertIn("manifests scoped to workspace web/", out)
        self.assertIn("- package_manager: pnpm", out)
        self.assertIn("## Scripts (run: pnpm <name>)", out)
        self.assertIn("- pnpm dev", out)
        # No cd-prefixed workspace commands in subtree mode.
        self.assertNotIn("cd web &&", out)

    def test_purpose_still_describes_the_repo_in_subtree_mode(self):
        out = self._run(DIFY_LIKE, cwd="web")
        self.assertIn("- purpose: Dify-like is an open-source platform for building things.", out)


class RootLockfileWorkspaceTest(unittest.TestCase):
    """lockfile がリポジトリのルートにだけある JS workspace (pnpm / npm / yarn /
    bun workspace の普通の形) でも、workspace の中の package manager が消えない。
    package manager は workspace の dir に lockfile が無ければ、repo のルートまで
    遡った最も近い JS の lockfile から取る。"""

    # (label, ルートに置く lockfile, pm, 実行の接頭辞)
    PMS = (
        ("pnpm lock", "pnpm-lock.yaml", "pnpm", "pnpm"),
        ("pnpm workspace yaml only", "pnpm-workspace.yaml", "pnpm", "pnpm"),
        ("npm", "package-lock.json", "npm", "npm run"),
        ("yarn", "yarn.lock", "yarn", "yarn"),
        ("bun text lock", "bun.lock", "bun", "bun run"),
        ("bun binary lock", "bun.lockb", "bun", "bun run"),
    )

    @staticmethod
    def _files(lockfile, extra=None):
        files = {
            "package.json": {"name": "mono", "private": True, "workspaces": ["apps/*"]},
            lockfile: "",
            "apps/web/package.json": {
                "name": "web",
                "scripts": {"dev": "next dev", "test": "vitest"},
                "dependencies": {"next": "15.1.0", "react": "19.0.0"},
            },
            "apps/web/src/app/page.tsx": "export default () => null\n",
            "apps/api/package.json": {"name": "api", "scripts": {"test": "vitest"}},
            "apps/api/src/index.ts": "export {}\n",
        }
        files.update(extra or {})
        return files

    @staticmethod
    def _run(files, cwd=None, under=None):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp).resolve()
            root = base / "repo"
            root.mkdir()
            _write(root, files)
            if under:
                _write(base, under)
            return summarize_repo(root, AnalysisConfig(), is_git=False,
                                  cwd=(root / cwd) if cwd else None)

    def test_subtree_mode_keeps_the_pm_scripts_heading_and_likely_commands(self):
        for label, lockfile, pm, prefix in self.PMS:
            with self.subTest(label):
                out = self._run(self._files(lockfile), cwd="apps/web")
                self.assertIn("manifests scoped to workspace apps/web/", out)
                self.assertIn(f"- package_manager: {pm}", out)
                self.assertIn(f"## Scripts (run: {prefix} <name>)", out)
                self.assertIn("## Likely Commands", out)
                self.assertIn(f"- {prefix} dev", out)
                self.assertIn(f"- {prefix} test", out)

    def test_root_mode_lists_the_workspace_pm_and_cd_commands(self):
        for label, lockfile, pm, prefix in self.PMS:
            with self.subTest(label):
                out = self._run(self._files(lockfile))
                self.assertIn(f"apps/web ({pm}: ", out)
                self.assertIn(f"apps/api ({pm}", out)
                self.assertIn(f"- cd apps/web && {prefix} test", out)
                self.assertIn(f"- cd apps/api && {prefix} test", out)

    def test_nested_workspace_inherits_through_intermediate_directories(self):
        files = self._files("pnpm-lock.yaml", {
            "apps/group/inner/package.json": {"name": "inner", "scripts": {"test": "vitest"}},
        })
        out = self._run(files, cwd="apps/group/inner")
        self.assertIn("- package_manager: pnpm", out)

    def test_nearest_lockfile_wins_over_the_root_one(self):
        # apps/ の lockfile は root の lockfile より近い。workspace 自身の
        # lockfile は両方に勝つ。
        files = self._files("pnpm-lock.yaml", {
            "apps/yarn.lock": "",
            "apps/api/package-lock.json": "",
        })
        out = self._run(files)
        self.assertIn("apps/web (yarn: ", out)
        self.assertIn("apps/api (npm", out)
        self.assertIn("- package_manager: pnpm", self._run(files))

    def test_own_lockfile_is_unchanged(self):
        # 従来どおり workspace 側に lockfile がある形は、root の lockfile に
        # 引きずられない。
        files = self._files("package-lock.json", {"apps/web/pnpm-lock.yaml": ""})
        out = self._run(files, cwd="apps/web")
        self.assertIn("- package_manager: pnpm", out)
        self.assertIn("## Scripts (run: pnpm <name>)", out)

    def test_only_js_lockfiles_are_inherited(self):
        # uv.lock / poetry.lock は Python project 自身の dir にあるのが普通。
        # root のものを workspace へ引き継がない。package.json の無い dir も
        # (Python の workspace なので) JS の lockfile を引き継がない。
        for label, lockfile, expected in (
            ("uv at root, python workspace", "uv.lock", "python"),
            ("poetry at root, python workspace", "poetry.lock", "python"),
            ("pnpm at root, python workspace", "pnpm-lock.yaml", "python"),
        ):
            with self.subTest(label):
                files = {
                    "package.json": {"name": "mono"},
                    lockfile: "",
                    "svc/pyproject.toml": '[project]\nname = "svc"\n',
                    "svc/app.py": "x = 1\n",
                }
                out = self._run(files)
                self.assertIn(f"svc ({expected})", out)
        files = {
            "package.json": {"name": "mono"},
            "uv.lock": "",
            "apps/web/package.json": {"name": "web", "scripts": {"dev": "vite"}},
            "apps/web/src/main.ts": "export {}\n",
        }
        out = self._run(files, cwd="apps/web")
        self.assertNotIn("- package_manager:", out)
        self.assertNotIn("## Scripts (run:", out)

    def test_never_looks_above_the_repo_root(self):
        # repo の外 (親 dir) の lockfile は拾わない。
        files = {
            "package.json": {"name": "mono", "workspaces": ["apps/*"]},
            "apps/web/package.json": {"name": "web", "scripts": {"dev": "vite"}},
            "apps/web/src/main.ts": "export {}\n",
        }
        out = self._run(files, cwd="apps/web", under={"pnpm-lock.yaml": ""})
        self.assertNotIn("- package_manager:", out)
        out = self._run(files, under={"pnpm-lock.yaml": ""})
        self.assertNotIn("pnpm", out)

    def test_other_manifest_pm_is_not_overridden_by_an_inherited_lockfile(self):
        # workspace が自分の pm (deno / cargo) を持つなら、root の JS lockfile は使わない。
        files = self._files("pnpm-lock.yaml", {
            "apps/web/deno.json": "{}",
            "apps/api/Cargo.toml": '[package]\nname = "api"\n',
        })
        out = self._run(files)
        self.assertIn("apps/web (deno", out)
        self.assertIn("apps/api (cargo", out)


if __name__ == "__main__":
    unittest.main()
