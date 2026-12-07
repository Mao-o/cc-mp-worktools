"""先頭に BOM (U+FEFF) が付いた設定ファイルも、BOM なしと同じ出力になる。

Windows のエディタが付ける BOM で、JSON の先頭が壊れて package.json が「無い」扱いに
なっていた。設定ファイルの読み込みは core/fs.py の ``load_json`` / ``read_text`` に
集まっているので、そこを通る各ファイルを、BOM あり / なしの 2 通りで同じ出力になることで
固定する。

このファイルのソースには BOM の実文字を入れない (``chr(0xFEFF)`` で作る)。
"""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

import _testutil  # noqa: F401  (sys.path 整備)

from cli import summarize_repo
from core.context import AnalysisConfig
from core.fs import load_json, read_text

BOM_CHAR = chr(0xFEFF)
BOM = BOM_CHAR.encode("utf-8")

PACKAGE_JSON = json.dumps({
    "name": "x",
    "description": "A sample web app for testing",
    "scripts": {"dev": "vite", "test": "vitest"},
    "dependencies": {"react": "^19.0.0", "next": "15.1.0"},
})


def _write(root: Path, files: dict, with_bom: set) -> None:
    for rel, content in files.items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        data = content if isinstance(content, bytes) else content.encode("utf-8")
        p.write_bytes((BOM + data) if rel in with_bom else data)


def _run(files: dict, with_bom: set, cwd: str | None = None) -> str:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp).resolve()
        _write(root, files, with_bom)
        for rel in with_bom:
            assert (root / rel).read_bytes().startswith(BOM), rel
        out = summarize_repo(
            root, AnalysisConfig(), is_git=False, cwd=(root / cwd) if cwd else None,
        )
        return out.replace(str(root), "<ROOT>")


class SourceHasNoLiteralBomTest(unittest.TestCase):
    def test_this_file_has_no_literal_bom(self):
        # 実文字の BOM は diff・エディタで見えず、保存のたびに消える・増える。
        raw = Path(__file__).read_bytes()
        self.assertNotIn(BOM, raw)


class LoaderTest(unittest.TestCase):
    def test_load_json_and_read_text_strip_a_leading_bom(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "a.json"
            p.write_bytes(BOM + b'{"a": 1}')
            self.assertEqual(load_json(p), {"a": 1})
            self.assertEqual(read_text(p), '{"a": 1}')
            self.assertFalse(read_text(p).startswith(BOM_CHAR))

    def test_bom_in_the_middle_is_left_alone(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "a.txt"
            p.write_bytes(b"x" + BOM + b"y")
            self.assertEqual(read_text(p), "x" + BOM_CHAR + "y")

    def test_read_text_limit_counts_characters_after_the_bom(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "a.txt"
            p.write_bytes(BOM + b"abcdef")
            self.assertEqual(read_text(p, limit=3), "abc")

    def test_invalid_json_with_bom_is_still_none(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "a.json"
            p.write_bytes(BOM + b"{not json")
            self.assertIsNone(load_json(p))


class PackageJsonBomTest(unittest.TestCase):
    FILES = {"package.json": PACKAGE_JSON, "pnpm-lock.yaml": "lockfileVersion: '9.0'\n"}

    def test_bom_package_json_is_read(self):
        out = _run(self.FILES, {"package.json"})
        self.assertIn("- purpose: A sample web app for testing", out)
        self.assertIn("nextjs", out)
        self.assertIn("react", out)
        self.assertIn("- major_dependencies:", out)
        self.assertIn("## Scripts (run: pnpm <name>)", out)
        self.assertIn("- pnpm dev", out)

    def test_workspace_package_json_with_bom(self):
        files = {
            "package.json": json.dumps({"name": "mono", "private": True}),
            "pnpm-lock.yaml": "",
            "apps/web/package.json": PACKAGE_JSON,
            "apps/web/src/app/page.tsx": "export default () => null\n",
        }
        for cwd in (None, "apps/web"):
            with self.subTest(cwd=cwd):
                self.assertEqual(
                    _run(files, {"apps/web/package.json"}, cwd=cwd),
                    _run(files, set(), cwd=cwd),
                )


class ConfigFilesBomTest(unittest.TestCase):
    """core/fs.py の読み込みを通る設定ファイルごとに、BOM あり = BOM なし。"""

    # (label, files, BOM を付けるファイル, 出力に現れるべき文字列)
    CASES = (
        ("pyproject description + dependencies",
         {"pyproject.toml": '[project]\nname = "p"\ndescription = "A BOM python lib"\ndependencies = ["fastapi"]\n',
          "p/a.py": "x = 1\n"},
         {"pyproject.toml"}, ("- purpose: A BOM python lib", "fastapi")),
        ("pyproject firebase dependency (tomllib)",
         {"pyproject.toml": '[project]\nname = "p"\ndependencies = ["firebase-admin"]\n', "a.py": "x = 1\n"},
         {"pyproject.toml"}, ("firebase",)),
        ("composer.json",
         {"composer.json": json.dumps({"description": "A BOM php lib", "require": {"laravel/framework": "^11"}})},
         {"composer.json"}, ("- purpose: A BOM php lib", "laravel/framework@11")),
        ("requirements.txt",
         {"requirements.txt": "flask==3.0\n", "a.py": "x = 1\n"},
         {"requirements.txt"}, ("flask@3.0",)),
        ("env example",
         {"package.json": json.dumps({"name": "x"}), ".env.example": "FIRST_KEY=\nOTHER=1\n"},
         {".env.example"}, ("- FIRST_KEY",)),
        ("pytest.ini",
         {"pyproject.toml": '[project]\nname = "p"\n', "pytest.ini": "[pytest]\npython_files = check_*.py\n",
          "p/check_a.py": "def test_a(): pass\n"},
         {"pytest.ini"}, ("- python -m pytest",)),
        (".tool-versions and .python-version",
         {"package.json": json.dumps({"name": "x"}), ".tool-versions": "nodejs 20.1.0\n", ".python-version": "3.12.1\n"},
         {".tool-versions", ".python-version"}, ("nodejs 20.1.0", "python 3.12.1")),
        ("pubspec description on the first line",
         {"pubspec.yaml": "description: A BOM dart app\nname: d\n"},
         {"pubspec.yaml"}, ("- purpose: A BOM dart app",)),
    )

    def test_output_equals_the_bom_free_output(self):
        for label, files, bom_files, expected in self.CASES:
            with self.subTest(label):
                with_bom = _run(files, bom_files)
                without = _run(files, set())
                self.assertEqual(with_bom, without)
                for needle in expected:
                    self.assertIn(needle, with_bom)
                self.assertNotIn(BOM_CHAR, with_bom)


if __name__ == "__main__":
    unittest.main()
