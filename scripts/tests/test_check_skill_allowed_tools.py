"""scripts/check_skill_allowed_tools.py の回帰テスト (CLI を subprocess で実行する)。

fixture の repo root を tempdir に作り、`--root` で指して終了コードと出力を見る。
"""
from __future__ import annotations

import importlib.util
import pathlib
import shutil
import subprocess
import sys
import tempfile
import unittest

SCRIPT = pathlib.Path(__file__).resolve().parent.parent / "check_skill_allowed_tools.py"
REPO_ROOT = SCRIPT.parent.parent

# スクリプトの ALLOWLIST の範囲に入る skill の相対パス (例外が効く範囲の確認用)
ALLOWED_REL = "plugins/llms-docs/skills/researching-ai-sdk/SKILL.md"
ALLOWED_SCOPE = "plugins/llms-docs/skills/"
CODEX_REL = "plugins/codex-pr-review/skills/iterating-pr-codex-reviews/SKILL.md"

# 見えない文字はコードポイントで書く
BOM = chr(0xFEFF)  # ZWNBSP。JS の `\s` に入り、Python の `\s` に入らない
NBSP = chr(0xA0)  # JS と Python の両方の `\s` に入る
NEL = chr(0x85)  # Python の `\s` に入り、JS の `\s` に入らない
# JS の `\s` のうち、上の 2 つと LF・CR を除いた残り (TAB VT FF SP、Zs の残り、LS PS)
OTHER_JS_WS = (
    0x09, 0x0B, 0x0C, 0x20, 0x1680, 0x2000, 0x200A, 0x2028, 0x2029, 0x202F, 0x205F, 0x3000,
)
# Python の `\s` にだけ入る文字 (JS の `\s` に入らない)
PY_ONLY_WS = (0x1C, 0x1D, 0x1E, 0x1F, 0x85)

try:
    import yaml  # type: ignore[import-untyped]
except ImportError:  # CI には無い。手元にあるときだけ突き合わせる
    yaml = None

# FAIL になるべき frontmatter の本文 → stderr に出るべき文字列
FAIL_CASES: dict[str, tuple[str, str]] = {
    "trailing_star_list": ('allowed-tools:\n  - Bash(python3 "a/b.py" *)\n', "ワイルドカード"),
    "star_in_middle": ("allowed-tools:\n  - Bash(git * status)\n", "`Bash(git * status)`"),
    "legacy_prefix_star": ("allowed-tools:\n  - Bash(git:*)\n", "`Bash(git:*)`"),
    "bare_bash_list": ("allowed-tools:\n  - Read\n  - Bash\n", "`Bash` — Bash 単独"),
    "bare_bash_scalar": ("allowed-tools: Bash Read Write\n", "`Bash` — Bash 単独"),
    "star_in_scalar": ("allowed-tools: Read Bash(gh pr view *) Write\n", "`Bash(gh pr view *)`"),
    "flow_list_bare": ("allowed-tools: [Read, Bash]\n", "`Bash` — Bash 単独"),
    "flow_list_star": ("allowed-tools: [Read, 'Bash(ls *)']\n", "`Bash(ls *)`"),
    "quoted_list_item": ('allowed-tools:\n  - "Bash(ls *)"\n', "`Bash(ls *)`"),
    "unindented_list": ("allowed-tools:\n- Bash(ls *)\n", "`Bash(ls *)`"),
    "star_after_good_entry": (
        "allowed-tools:\n  - Bash(gh auth status)\n  - Bash(gh pr *)\n",
        "`Bash(gh pr *)`",
    ),
    # 以下、自前 parser が読み違えていた形 (マージ前レビューの指摘)
    "block_item_comment": ("allowed-tools:\n  - Bash(ls *)  # read only\n", "`Bash(ls *)` —"),
    "quoted_item_comment": ('allowed-tools:\n  - "Bash(ls *)" # c\n', "`Bash(ls *)` —"),
    "flow_bare_comment": ("allowed-tools: [Read, Bash]  # c\n", "`Bash` — Bash 単独"),
    "flow_star_comment": ("allowed-tools: [Read, Bash(git *)]  # note\n", "`Bash(git *)` —"),
    "col0_comment_between_items": ("allowed-tools:\n  - Read\n# note\n  - Bash\n", "`Bash` —"),
    "col0_comment_after_key": ("allowed-tools:\n# c\n  - Bash\n", "`Bash` —"),
    "multiline_flow": ("allowed-tools: [Read,\n  Bash(ls *)]\n", "`Bash(ls *)` —"),
    "multiline_flow_open_alone": (
        "allowed-tools: [\n  Read,\n  Bash(git *)\n]\n",
        "`Bash(git *)` —",
    ),
    "unclosed_flow": ("allowed-tools: [Read,\n  Read\n", "閉じていない"),
    "double_quoted_scalar": ('allowed-tools: "Read Bash(git *)"\n', "`Bash(git *)` —"),
    "single_quoted_scalar": ("allowed-tools: 'Read, Bash'\n", "`Bash` —"),
    "nested_flow_in_item": ("allowed-tools:\n  - [Bash]\n", "解釈できない付与 `[Bash]`"),
    "space_before_colon": ("allowed-tools : Bash\n", "`Bash` —"),
    "quoted_key": ('"allowed-tools": Bash\n', "`Bash` —"),
    "complex_key": ("? allowed-tools\n: Bash\n", "キーとして読めない行"),
    "complex_key_next_to_disallowed": (
        "disallowed-tools: WebSearch\n? allowed-tools\n: Bash\n",
        "キーとして読めない行",
    ),
    "duplicate_key":("allowed-tools: Read\nallowed-tools: Bash\n", "2 回以上"),
    "trailing_space_in_entry": ("allowed-tools:\n  - 'Bash(ls *) '\n", "`Bash(ls *)` —"),
    "tab_after_dash": ("allowed-tools:\n  -\tBash\n", "`Bash` —"),
    "space_in_tool": ("allowed-tools:\n  - Bash (ls *)\n", "解釈できない付与 `Bash (ls *)`"),
    "hash_inside_parens": ("allowed-tools:\n  - Bash(echo a #b)\n", "YAML ではコメントになる"),
    "dash_no_space_col0": ("allowed-tools:\n-Bash\n", "解析できない Bash"),
    "quoted_comma_inside_flow": (
        'allowed-tools: [Read, "Bash(git log, *)"]\n',
        "`Bash(git log, *)` —",
    ),
    "block_scalar": ("allowed-tools: |\n  Read Bash(ls *)\n", "`Bash(ls *)` —"),
}

PASS_CASES: dict[str, str] = {
    "exact_entries": (
        "allowed-tools:\n  - Bash(gh auth status)\n"
        '  - Bash(python3 "${CLAUDE_PLUGIN_ROOT}/s.py" show)\n  - AskUserQuestion\n'
    ),
    "star_in_non_bash_tool": "allowed-tools:\n  - Read(src/*)\n",
    "no_allowed_tools": "description: x\n",
    "next_key_is_not_a_continuation": "allowed-tools:\n  - Read\nmetadata:\n  author: Bash\n",
    "scalar_exact": "allowed-tools: Read Bash(ls) Write\n",
    "exact_with_comment": "allowed-tools:\n  - Bash(ls)  # read only\n  - Read\n",
    "flow_exact_multiline": "allowed-tools: [Read,\n  Bash(git status)]\n",
    "key_word_in_other_value": "description: allowed-tools の説明\nallowed-tools:\n  - Read\n",
    "disallowed_tools_plain": "disallowed-tools: WebSearch\n",
    "disallowed_tools_quoted": '"disallowed-tools": WebSearch\n',
    "disallowed_tools_single_quoted": "'disallowed-tools': WebSearch\n",
    "disallowed_tools_with_allowed": "allowed-tools:\n  - Read\ndisallowed-tools: Bash\n",
    # 語の境界の前側: `\w` (disallowed の `s`) だけでなく `-` も、別の語の一部として当てない
    "hyphen_prefixed_key": "x-allowed-tools: WebSearch\n",
    "hash_without_space":"allowed-tools:\n  - Bash(git log --format=#%h)\n",
}


def _run(root: pathlib.Path, script: pathlib.Path = SCRIPT, *, explicit_root: bool = True):
    cmd = [sys.executable, str(script)]
    if explicit_root:
        cmd += ["--root", str(root)]
    return subprocess.run(cmd, capture_output=True, text=True, check=False)


def _load_module():
    spec = importlib.util.spec_from_file_location("check_skill_allowed_tools", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class FixtureCase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = pathlib.Path(self._tmp.name)

    def skill(self, rel: str, frontmatter_body: str, prefix: str = "") -> None:
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            f"{prefix}---\nname: x\n{frontmatter_body}---\n\n# body\n", encoding="utf-8"
        )

    def ok_skill(self) -> None:
        self.skill("plugins/p/skills/ok/SKILL.md", "allowed-tools:\n  - Read\n")


class WildcardDetection(FixtureCase):
    def assert_fails(self, body: str, needle: str, prefix: str = "") -> None:
        self.ok_skill()
        self.skill("plugins/p/skills/bad/SKILL.md", body, prefix)
        r = _run(self.root)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("plugins/p/skills/bad/SKILL.md", r.stderr)
        self.assertIn(needle, r.stderr)

    def assert_passes(self, body: str) -> None:
        self.ok_skill()
        self.skill("plugins/p/skills/good/SKILL.md", body)
        r = _run(self.root)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_cases_fail(self) -> None:
        for label, (body, needle) in FAIL_CASES.items():
            with self.subTest(label):
                self.setUp()
                self.assert_fails(body, needle)

    def test_bom_is_not_skipped(self) -> None:
        self.assert_fails("allowed-tools: Bash\n", "`Bash` —", prefix="\ufeff")

    def test_cases_pass(self) -> None:
        for label, body in PASS_CASES.items():
            with self.subTest(label):
                self.setUp()
                self.assert_passes(body)

    def test_reason_names_the_entry(self) -> None:
        self.ok_skill()
        self.skill("plugins/p/skills/bad/SKILL.md", "allowed-tools:\n  - Bash(ls *)\n")
        r = _run(self.root)
        self.assertIn("`Bash(ls *)`", r.stderr)


@unittest.skipUnless(yaml is not None, "PyYAML が無い環境では突き合わせない")
class AgreesWithYaml(unittest.TestCase):
    """自前 parser が問題なしとした読みは、YAML の読みと一致する。"""

    def test_parser_agrees_with_yaml_or_fails_closed(self) -> None:
        mod = _load_module()
        bodies = {k: v[0] for k, v in FAIL_CASES.items()} | PASS_CASES
        for label, body in bodies.items():
            with self.subTest(label):
                fm = body.rstrip("\n").split("\n")
                entries, problems = mod.parse_allowed_tools(fm)
                if problems or any(mod.violation(e) for e in entries):
                    continue  # 検査が FAIL にする形 (fail closed)。PASS にする読みだけを比べる
                try:
                    data = yaml.safe_load(body)
                except yaml.YAMLError:
                    self.fail(f"YAML として不正なのに問題なしと読んだ: {entries}")
                value = (data or {}).get("allowed-tools")
                if value is None:
                    expected: list[str] = []
                elif isinstance(value, str):
                    expected = [mod._unquote(t).strip() for t in mod._split_tokens(value)]
                else:
                    expected = [str(v).strip() for v in value]
                self.assertEqual(entries, expected)


# 検査が読めない形の frontmatter (`---` の間の本文。__V__ に allowed-tools の値を入れる)。
# 多くは Claude Code (CLI 2.1.337 の `claude plugin validate` で実測) も allowed-tools を読む形で、
# 以前の検査は行単位で読んで Bash 単独でも PASS にしていた。Claude Code が読まない形 (YAML として
# 壊れている・トップレベルが mapping でない・key の綴りが違う) も、検査が読める形ではないので FAIL にする。
# 値 → 理由の種類 ("indent" = 最初の key の行が字下げ、"line" = 字下げなしの `key: value` の行ではない)
SHAPE_FAIL_CASES: dict[str, tuple[str, str]] = {
    # 1. 全部の key を空白で字下げ (と、空白・引用符・コメント・`...` を足した隣の形)
    "indent_spaces": ("  name: s\n  description: d\n  allowed-tools: __V__\n", "indent"),
    "indent_one_space": (" name: s\n allowed-tools: __V__\n", "indent"),
    "indent_after_comment": ("# c\n  name: s\n  allowed-tools: __V__\n", "indent"),
    "indent_after_indented_comment": ("  # c\n  name: s\n  allowed-tools: __V__\n", "indent"),
    "indent_after_blank": ("\n  name: s\n  allowed-tools: __V__\n", "indent"),
    "indent_quoted_key_comment": ('  name: s\n  "allowed-tools": __V__  # c\n', "indent"),
    "indent_block_list": ("  name: s\n  allowed-tools:\n    - __V__\n", "indent"),
    "indent_allowed_tools_first": ("  allowed-tools: __V__\n  name: s\n", "indent"),
    "indent_document_end": ("  name: s\n  allowed-tools: __V__\n...\n", "indent"),
    "indent_crlf": ("  name: s\r\n  allowed-tools: __V__\r\n", "indent"),
    "indent_after_bom": (BOM + "  name: s\n  allowed-tools: __V__\n", "line"),
    "indent_nbsp": (NBSP + "name: s\n" + NBSP + "allowed-tools: __V__\n", "indent"),
    # 2. 全部の key をタブで字下げ (Claude Code はタブを空白に置き換えて読み直す)
    "tab_indent": ("\tname: s\n\tdescription: d\n\tallowed-tools: __V__\n", "indent"),
    "tab_indent_twice": ("\t\tname: s\n\t\tallowed-tools: __V__\n", "indent"),
    "tab_and_space_indent": ("\t name: s\n\t allowed-tools: __V__\n", "indent"),
    "tab_indent_comment": ("\tname: s\n\tallowed-tools: __V__  # c\n", "indent"),
    "tab_indent_list": ("\tname: s\n\tallowed-tools:\n\t\t- __V__\n", "indent"),
    "tab_indent_first_key_only": ("\tallowed-tools: __V__\nname: s\n", "indent"),
    # 3. flow mapping
    "flow_mapping": ("{name: s, description: d, allowed-tools: __V__}\n", "line"),
    "flow_mapping_multiline": ("{\n  name: s,\n  allowed-tools: __V__\n}\n", "line"),
    "flow_mapping_col0_lines": ("{\nname: s,\nallowed-tools: __V__\n}\n", "line"),
    "flow_mapping_comment": ("{name: s, allowed-tools: __V__}  # c\n", "line"),
    "flow_mapping_after_comment": ("# c\n{name: s, allowed-tools: __V__}\n", "line"),
    "flow_mapping_spaces_quoted": ('{ name : s , "allowed-tools" : __V__ }\n', "line"),
    "flow_mapping_indented": ("  {name: s, allowed-tools: __V__}\n", "indent"),
    "flow_mapping_document_end": ("{name: s, allowed-tools: __V__}\n...\n", "line"),
    "flow_mapping_tagged": ("!!map {name: s, allowed-tools: __V__}\n", "line"),
    "flow_mapping_anchored": ("&a {name: s, allowed-tools: __V__}\n", "line"),
    # 4. エスケープした key
    "escaped_key_x2d": ('name: s\n"allowed\\x2dtools": __V__\n', "line"),
    "escaped_key_u002d": ('name: s\n"allowed\\u002Dtools": __V__\n', "line"),
    "escaped_key_U": ('name: s\n"allowed\\U0000002dtools": __V__\n', "line"),
    "escaped_key_first_char": ('name: s\n"\\x61llowed-tools": __V__\n', "line"),
    "escaped_key_space_comment": ('name: s\n"allowed\\x2dtools" : __V__  # c\n', "line"),
    "escaped_key_block_list": ('name: s\n"allowed\\x2dtools":\n  - __V__\n', "line"),
    "escaped_key_first_line": ('"allowed\\x2dtools": __V__\nname: s\n', "line"),
    "escaped_key_in_flow": ('{name: s, "allowed\\x2dtools": __V__}\n', "line"),
    "escaped_key_indented": ('  name: s\n  "allowed\\x2dtools": __V__\n', "indent"),
    "escaped_key_tagged": ('name: s\n!!str "allowed\\x2dtools": __V__\n', "line"),
    "escaped_key_complex": ('name: s\n? "allowed\\x2dtools"\n: __V__\n', "line"),
    "single_quoted_backslash_key": ("name: s\n'allowed\\x2dtools': __V__\n", "line"),
    # 5. merge key
    "merge_key": ("name: s\n<<: {allowed-tools: __V__}\n", "line"),
    "merge_key_space_comment": ("name: s\n<< : {allowed-tools: __V__}  # c\n", "line"),
    "merge_key_block": ("name: s\n<<:\n  allowed-tools: __V__\n", "line"),
    "merge_key_list": ("name: s\n<<: [{allowed-tools: __V__}]\n", "line"),
    "merge_key_first": ("<<: {allowed-tools: __V__}\nname: s\n", "line"),
    "merge_key_double_quoted": ('name: s\n"<<": {allowed-tools: __V__}\n', "line"),
    "merge_key_single_quoted": ("name: s\n'<<': {allowed-tools: __V__}\n", "line"),
    "merge_key_escaped": ('name: s\n"\\x3c<": {allowed-tools: __V__}\n', "line"),
    "merge_key_alias": ("name: s\nbase: &b {allowed-tools: __V__}\n<<: *b\n", "line"),
    "merge_key_tagged": ("name: s\n!!merge <<: {allowed-tools: __V__}\n", "line"),
    "merge_key_document_end": ("name: s\n<<: {allowed-tools: __V__}\n...\n", "line"),
    "merge_key_under_explicit": ("name: s\nallowed-tools: Read\n<<: {allowed-tools: __V__}\n", "line"),
    # ほかの `key: value` でない行
    "tagged_key": ("name: s\n!!str allowed-tools: __V__\n", "line"),
    "anchored_key": ("name: s\n&a allowed-tools: __V__\n", "line"),
    "top_level_list": ("- name: s\n  allowed-tools: __V__\n", "line"),
    "document_end": ("name: s\nallowed-tools: __V__\n...\n", "line"),
    "document_end_then_document": ("name: s\n...\nallowed-tools: __V__\n", "line"),
    "directive": ("%YAML 1.2\nname: s\nallowed-tools: __V__\n", "line"),
    "no_space_after_colon": ("name:s\nallowed-tools: __V__\n", "line"),
    "nbsp_before_colon": ("name: s\nallowed-tools" + NBSP + ": __V__\n", "line"),
    # 語でない key (`.` を含む) も、検査が読める形に入れない
    "dotted_key": ("name: s\nx.y: z\nallowed-tools: __V__\n", "line"),
    # allowed-tools が無くても FAIL
    "indent_no_allowed_tools": ("  name: s\n  description: d\n", "indent"),
    "flow_mapping_no_allowed_tools": ("{name: s, description: d}\n", "line"),
}

# 検査が読める形 (この形の隣で、読める形のまま残すもの)。Read なら PASS、Bash 単独なら Bash 単独で FAIL
SHAPE_PASS_CASES: dict[str, str] = {
    "plain": "name: s\ndescription: d\nallowed-tools: __V__\n",
    "comment_first": "# c\nname: s\nallowed-tools: __V__\n",
    "indented_comment_first": "  # c\nname: s\nallowed-tools: __V__\n",
    "tab_comment_first": "\t# c\nname: s\nallowed-tools: __V__\n",
    "blank_first": "\nname: s\nallowed-tools: __V__\n",
    "whitespace_line_first": "  \t\nname: s\nallowed-tools: __V__\n",
    "unindented_list": "name: s\nallowed-tools:\n- __V__\n",
    "unindented_list_after_comment": "name: s\nallowed-tools:\n# c\n- __V__\n",
    "tab_list_item": "name: s\nallowed-tools:\n\t- __V__\n",
    "underscore_key": "name: s\nwhen_to_use: x\nallowed-tools: __V__\n",
    "upper_digit_key": "name: s\nX-Key_2: v\nallowed-tools: __V__\n",
    "block_scalar": "name: s\ndescription: |\n  a\n\n  b: c\n  {x}\nallowed-tools: __V__\n",
    "nested_mapping": "name: s\nmetadata:\n  author: a\n  <<: {x: 1}\n  tags: [x, y]\nallowed-tools: __V__\n",
    "flow_value_multiline": "name: s\nmetadata: {a: 1,\n  b: 2}\nallowed-tools: __V__\n",
    "double_quoted_key": 'name: s\n"allowed-tools": __V__\n',
    "single_quoted_key": "name: s\n'allowed-tools': __V__\n",
    "space_before_colon": "name: s\nallowed-tools : __V__\n",
    "tab_before_colon": "name: s\nallowed-tools\t: __V__\n",
    "tab_after_colon": "name:\ts\nallowed-tools: __V__\n",
    "empty_value": "name: s\nmodel:\nallowed-tools: __V__\n",
    "trailing_whitespace": "name: s   \ndescription: d\t\nallowed-tools: __V__\n",
    "bom_on_first_line": BOM + "name: s\nallowed-tools: __V__\n",
    "crlf": "name: s\r\nallowed-tools: __V__\r\n",
    "no_allowed_tools": "name: s\ndescription: d\n",
    "flow_list_close_col0": "name: s\nallowed-tools: [\n  __V__,\n  Grep\n]\n",
    "flow_list_close_col0_comment": "name: s\nallowed-tools: [\n  __V__\n] # c\n",
    "flow_mapping_value_close_col0": "name: s\nmetadata: {\n  a: 1\n}\nallowed-tools: __V__\n",
    "flow_nested_close_col0": "name: s\nmetadata: {a: [\n  1\n]}\nallowed-tools: __V__\n",
    "flow_list_close_col0_tab_comment": "name: s\nallowed-tools: [\n  __V__\n]\t# c\n",
    "flow_list_close_col0_trailing_space": "name: s\nallowed-tools: [\n  __V__,\n  Grep\n]  \n",
}


class UnreadableShapes(FixtureCase):
    """検査が読めない形の frontmatter は、allowed-tools の有無に関係なく FAIL にする。

    Claude Code (CLI 2.1.337 の `claude plugin validate` で実測) は frontmatter を YAML として読み、
    全部の key を字下げした形 (タブも)・flow mapping・エスケープした key・merge key の allowed-tools も
    読む。検査は行単位で読むので、読める行だけでできた frontmatter 以外は通さない。
    """

    NEEDLE = {
        "indent": "検査が読めない形の frontmatter (最初の key の行が字下げされている",
        "line": "検査が読めない形の frontmatter (字下げなしの `key: value` の行ではない",
    }

    def write(self, body: str) -> None:
        self.ok_skill()
        path = self.root / "plugins/p/skills/bad/SKILL.md"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(f"---\n{body}---\n# body\n".encode("utf-8"))

    def test_unreadable_shapes_fail_whatever_the_value(self) -> None:
        for label, (body, kind) in SHAPE_FAIL_CASES.items():
            for value in ("Bash", "Read"):
                with self.subTest(label, value=value):
                    self.setUp()
                    self.write(body.replace("__V__", value))
                    r = _run(self.root)
                    self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
                    self.assertIn(f"plugins/p/skills/bad/SKILL.md: {self.NEEDLE[kind]}", r.stderr)

    def test_readable_shapes_stay_readable(self) -> None:
        for label, body in SHAPE_PASS_CASES.items():
            with self.subTest(label, value="Read"):
                self.setUp()
                self.write(body.replace("__V__", "Read"))
                r = _run(self.root)
                self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            if "__V__" not in body:
                continue
            with self.subTest(label, value="Bash"):
                # 読めているので、Bash 単独として FAIL にする (形の理由は出ない)
                self.setUp()
                self.write(body.replace("__V__", "Bash"))
                r = _run(self.root)
                self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
                self.assertIn("plugins/p/skills/bad/SKILL.md: `Bash` — Bash 単独", r.stderr)
                self.assertNotIn("検査が読めない形", r.stderr)

    def test_reason_names_the_first_unreadable_line(self) -> None:
        self.write("name: s\n<<: {allowed-tools: Read}\n{a: 1}\n")
        r = _run(self.root)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("ではない `<<: {allowed-tools: Read}`)", r.stderr)
        self.assertEqual(r.stderr.count("検査が読めない形"), 1, r.stderr)

    def test_reason_says_how_to_write_the_key(self) -> None:
        # 語でない key と `...` の行は、書き手から見ると `key: value` の行に見えるので、文面で直し方を示す
        self.write("name: s\nx.y: z\nallowed-tools: Read\n")
        r = _run(self.root)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("ではない `x.y: z`)。検査が読める key は語 (英数字・`_`・`-`)", r.stderr)
        self.assertIn("`...` の行は消し", r.stderr)

    def test_line_separators_yaml_does_not_split_on_fail(self) -> None:
        # Python の splitlines() は分けるが YAML は分けない文字。`# x<U+2028>name: s` は、検査では
        # コメントと key の 2 行、Claude Code (CLI 2.1.337 の validate で実測) ではコメント 1 行で、
        # 字下げした allowed-tools がトップレベルの key になる (以前の検査は PASS にしていた)
        for cp in (0x0B, 0x0C, 0x1C, 0x1D, 0x1E, 0x85, 0x2028, 0x2029):
            for shape, body in (
                ("comment", f"# x{chr(cp)}name: s\n  allowed-tools: __V__\n"),
                ("blank", f"  {chr(cp)}name: s\n  allowed-tools: __V__\n"),
            ):
                for value in ("Bash", "Read"):
                    with self.subTest(f"U+{cp:04X}", shape=shape, value=value):
                        self.setUp()
                        self.write(body.replace("__V__", value))
                        r = _run(self.root)
                        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
                        self.assertIn(f"改行でない行区切り U+{cp:04X} を含む", r.stderr)

    def test_line_separators_are_what_python_splits_and_yaml_does_not(self) -> None:
        # 検査が FAIL にする文字は、Python の splitlines() が行を分ける文字の全部から、YAML も行を
        # 分ける LF と CR を除いたもの。Python の版で行を分ける文字が増えたら、ここで気づく
        splits = {
            chr(cp) for cp in range(sys.maxunicode + 1) if len(f"a{chr(cp)}b".splitlines()) != 1
        }
        self.assertEqual(_load_module()._PY_ONLY_BREAKS, splits - {"\n", "\r"})


class EmptyAndSkipped(FixtureCase):
    def test_no_skills_is_failure(self) -> None:
        (self.root / "plugins").mkdir()
        r = _run(self.root)
        self.assertEqual(r.returncode, 1)
        self.assertIn("1 件も見つかりません", r.stderr)

    def test_skill_without_frontmatter_is_skipped(self) -> None:
        self.ok_skill()
        path = self.root / "plugins/p/skills/nofm/SKILL.md"
        path.parent.mkdir(parents=True)
        path.write_text("allowed-tools:\n  - Bash\n", encoding="utf-8")
        r = _run(self.root)
        self.assertEqual(r.returncode, 0, r.stderr)


class FrontmatterBoundary(FixtureCase):
    """frontmatter の切り出しを Claude Code と揃える (CLI 2.1.337 の `claude plugin validate` の実測)。

    先頭が開きの形でないものは Claude Code も frontmatter として読まない (skip で正しい)。
    開きがあって後ろに `---` が無いものは、Claude Code では skill の項目が 1 つも効かないので
    FAIL にする。閉じと読む形は `---` が単独の行でなくても読まれるので、そこで読み落とさない。
    """

    def write(self, name: str, text: str) -> None:
        self.ok_skill()
        path = self.root / f"plugins/p/skills/{name}/SKILL.md"
        path.parent.mkdir(parents=True)
        path.write_bytes(text.encode("utf-8"))

    HEAD = "---\nname: x\nallowed-tools: Bash\n"
    REST = "name: x\nallowed-tools: Bash\n---\n# body\n"

    def assert_reads_bash(self, cases: dict[str, str]) -> None:
        """Claude Code が allowed-tools を読む形。検査も読んで Bash 単独で FAIL にする。"""
        for label, text in cases.items():
            with self.subTest(label):
                self.setUp()
                self.write("bad", text)
                r = _run(self.root)
                self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
                self.assertIn("plugins/p/skills/bad/SKILL.md: `Bash` — Bash 単独", r.stderr)
                self.assertNotIn("閉じが", r.stderr)  # 単独の行の閉じをずれと数えない
                self.assertNotIn("閉じていない", r.stderr)

    def test_unclosed_forms_fail(self) -> None:
        # 開きの `---` の後ろに `---` が 1 つも無い (`...` は閉じにならない)。Claude Code は
        # frontmatter として読まず、name も description も allowed-tools も効かない
        cases = {
            "dots_end": self.HEAD + "...\n\n# body\n",
            "never_closed": self.HEAD + "\n# body\n",
            "open_only": "---\n",
        }
        for label, text in cases.items():
            with self.subTest(label):
                self.setUp()
                self.write("bad", text)
                r = _run(self.root)
                self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
                self.assertIn("plugins/p/skills/bad/SKILL.md: frontmatter が閉じていない", r.stderr)
                self.assertIn("name も description も allowed-tools も効かない", r.stderr)
                self.assertNotIn("Bash 単独", r.stderr)  # 読まれない項目は検査しない

    def test_non_opening_forms_are_skipped(self) -> None:
        # 先頭が開きの形でない。Claude Code も「frontmatter なし」と読み、allowed-tools も読まれない
        cases = {
            "open_four_dashes": "----\n" + self.REST,
            "open_with_suffix": "---x\n" + self.REST,
            "open_after_blank": "\n---\n" + self.REST,
            # 以前は行の strip で開きと読んで FAIL にしていた。緩む方向の変更なので固定する
            "open_after_space": " ---\n" + self.REST,
            "open_after_space_unclosed": " ---\nname: x\nallowed-tools: Bash\n# body\n",
            # U+0085 は Python の `\s` にあり、JS の `\s` に無い
            "open_nel": "---" + NEL + "\n" + self.REST,
            # Claude Code が落とす BOM は 1 つだけ
            "double_bom": BOM + BOM + "---\n" + self.REST,
        }
        # Python の `\s` にだけ入る文字は、JS の `\s` では空白でないので開きにならない
        cases |= {f"open_U+{cp:04X}": "---" + chr(cp) + "\n" + self.REST for cp in PY_ONLY_WS}
        for label, text in cases.items():
            with self.subTest(label):
                self.setUp()
                self.write("bad", text)
                r = _run(self.root)
                self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_js_whitespace_after_open_is_read(self) -> None:
        # Claude Code の正規表現の `\s` は JS のもので、U+FEFF も空白 (Python の `\s` には無い)
        self.assert_reads_bash(
            {
                "zwnbsp": "---" + BOM + "\n" + self.REST,
                "nbsp": "---" + NBSP + "\n" + self.REST,
            }
        )
        # 残りの JS の空白も 1 つずつ (CR は読むときに改行へ変わるので、ここでは試せない)
        self.assert_reads_bash(
            {f"U+{cp:04X}": "---" + chr(cp) + "\n" + self.REST for cp in OTHER_JS_WS}
        )

    def test_js_whitespace_after_close_is_alone(self) -> None:
        # 閉じの後ろの U+FEFF も JS の `\s` で、Claude Code は閉じの行として読む (ずれではない)
        self.assert_reads_bash(
            {
                "close_zwnbsp": self.HEAD + "---" + BOM + "\n# body\n",
                "close_sp_zwnbsp": self.HEAD + "--- " + BOM + "\n# body\n",
                "open_close_zwnbsp": "---" + BOM + "\n" + "name: x\nallowed-tools: Bash\n---" + BOM + "\n# body\n",
            }
        )

    def test_unclosed_forms_with_later_dashes_are_read(self) -> None:
        # `...` は閉じにならない。本文に後で `---` (水平線など) があると、Claude Code はそこまでを
        # frontmatter として読み、allowed-tools も効く
        self.assert_reads_bash(
            {
                "dots_end_then_hr": self.HEAD + "...\n\n# body\n\n---\n\nmore\n",
                "never_closed_then_hr": self.HEAD + "\n# body\n\n---\n\nmore\n",
            }
        )

    def test_not_alone_close_is_read_and_fails(self) -> None:
        # Claude Code が閉じと読む形。以前は skip で、Bash 単独が素通りしていた
        cases = {
            "suffix": self.HEAD + "---x\n\n# body\n",
            "four_dashes": self.HEAD + "----\n# body\n",
            "trailing_text": self.HEAD + "--- x\n# body\n",
        }
        for label, text in cases.items():
            with self.subTest(label):
                self.setUp()
                self.write("bad", text)
                r = _run(self.root)
                self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
                self.assertIn("plugins/p/skills/bad/SKILL.md", r.stderr)
                self.assertIn("閉じが `---` だけの行ではない", r.stderr)
                self.assertIn("`Bash` — Bash 単独", r.stderr)

    def test_indented_close_is_read(self) -> None:
        # 行としては `---` だけ (字下げ付き)。単独の行の閉じとして扱い、ずれとは数えない。
        # 以前から読めていて、Bash 単独として FAIL
        self.write("bad", self.HEAD + "  ---\n# body\n")
        r = _run(self.root)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("`Bash` — Bash 単独", r.stderr)
        self.assertNotIn("閉じが", r.stderr)

    def test_dashes_inside_a_value_truncate_like_claude_code(self) -> None:
        # 値の途中の `---` で Claude Code は閉じるので、後ろの allowed-tools は読まれない。
        # 読み方がずれる形なので FAIL にする
        self.write("bad", "---\nname: x\ndescription: a --- b\nallowed-tools: Read\n---\n")
        r = _run(self.root)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("閉じが `---` だけの行ではない", r.stderr)

    def test_crlf_and_trailing_space_delimiters_are_read(self) -> None:
        crlf = "---\r\nname: x\r\nallowed-tools: Bash\r\n---\r\n# body\r\n"
        self.write("crlf", crlf)
        r = _run(self.root)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("`Bash` — Bash 単独", r.stderr)
        self.assertNotIn("閉じが", r.stderr)  # 正常な閉じをずれと数えない
        self.setUp()
        self.write("sp", "---\t \nname: x\nallowed-tools: Bash\n---  \n# body\n")
        r = _run(self.root)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("`Bash` — Bash 単独", r.stderr)
        self.assertNotIn("閉じが", r.stderr)

    def test_close_at_eof_without_newline_is_read(self) -> None:
        self.write("eof", self.HEAD + "---")
        r = _run(self.root)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("`Bash` — Bash 単独", r.stderr)
        self.assertNotIn("閉じが", r.stderr)


class UnclosedFastPath(unittest.TestCase):
    """閉じの候補が無い入力は、frontmatter の正規表現を照合せずに FAIL の理由を返す。

    照合すると、開きの空白の後戻りごとに本文の末尾まで探すので二乗の時間になる
    (40 万行で 1 時間規模)。早期判定の経路を通ることを、照合の呼び出しの有無で確かめる。
    """

    def test_long_unclosed_input_skips_the_regex(self) -> None:
        mod = _load_module()
        real = mod._FRONTMATTER_RE
        calls: list[int] = []

        class _Spy:
            def match(self, text: str):
                calls.append(len(text))
                # 長い入力は本物に渡さない (早期判定が外れても二乗の照合で止まらないように)
                return real.match(text) if len(text) < 1000 else None

        mod._FRONTMATTER_RE = _Spy()
        fm, problems = mod._frontmatter_lines("---" + "\n" * 400_000 + "x")
        self.assertEqual(calls, [])
        self.assertIsNone(fm)
        self.assertEqual(len(problems), 1, problems)
        self.assertIn("frontmatter が閉じていない", problems[0])
        # 対照: 閉じがあれば照合する (spy が経路に入っていることの確認)
        fm, problems = mod._frontmatter_lines("---\nname: x\n---\n")
        self.assertEqual(len(calls), 1)
        self.assertEqual((fm, problems), (["name: x"], []))


class AllowlistScope(FixtureCase):
    def test_allowlisted_exact_entry_passes(self) -> None:
        self.skill(ALLOWED_REL, "allowed-tools:\n  - Read\n  - Bash\n")
        r = _run(self.root)
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_allowlist_does_not_cover_other_wildcard_in_same_skill(self) -> None:
        self.skill(ALLOWED_REL, "allowed-tools:\n  - Bash\n  - Bash(ls *)\n")
        r = _run(self.root)
        self.assertEqual(r.returncode, 1)
        self.assertIn("`Bash(ls *)`", r.stderr)

    def test_allowlist_does_not_cover_same_entry_in_other_skill(self) -> None:
        self.skill("plugins/other/skills/x/SKILL.md", "allowed-tools:\n  - Bash\n")
        r = _run(self.root)
        self.assertEqual(r.returncode, 1)
        self.assertIn("plugins/other/skills/x/SKILL.md", r.stderr)

    def test_stale_allowlist_entry_fails(self) -> None:
        self.skill(ALLOWED_REL, "allowed-tools:\n  - Read\n")
        r = _run(self.root)
        self.assertEqual(r.returncode, 1)
        self.assertIn("ALLOWLIST", r.stderr)

    def test_missing_allowlisted_skill_fails_under_default_root(self) -> None:
        # 既定の root (スクリプトの 1 つ上) では、許可リストの skill が消えても FAIL
        script = self.root / "scripts" / SCRIPT.name
        script.parent.mkdir()
        shutil.copy(SCRIPT, script)
        self.ok_skill()
        r = _run(self.root, script, explicit_root=False)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn(f"{ALLOWED_SCOPE}: ALLOWLIST", r.stderr)

    def test_new_skill_under_scope_passes_without_allowlist_edit(self) -> None:
        # skill の追加・削除で ALLOWLIST の変更が要らない
        self.skill("plugins/llms-docs/skills/brand-new/SKILL.md", "allowed-tools:\n  - Bash\n")
        r = _run(self.root)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_one_skill_without_bash_is_fine_while_another_uses_it(self) -> None:
        self.skill(ALLOWED_REL, "allowed-tools:\n  - Bash\n")
        self.skill("plugins/llms-docs/skills/gone-exact/SKILL.md", "allowed-tools:\n  - Read\n")
        r = _run(self.root)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_scope_does_not_cover_wildcard_in_scope_skill(self) -> None:
        self.skill("plugins/llms-docs/skills/new/SKILL.md", "allowed-tools:\n  - Bash(ls *)\n")
        self.skill(ALLOWED_REL, "allowed-tools:\n  - Bash\n")
        r = _run(self.root)
        self.assertEqual(r.returncode, 1)
        self.assertIn("plugins/llms-docs/skills/new/SKILL.md: `Bash(ls *)`", r.stderr)

    def test_symlink_out_of_scope_is_not_covered(self) -> None:
        self.skill(ALLOWED_REL, "allowed-tools:\n  - Bash\n")
        self.skill("external/x/SKILL.md", "allowed-tools:\n  - Bash\n")
        link = self.root / "plugins/llms-docs/skills/link"
        link.symlink_to("../../../external/x", target_is_directory=True)
        r = _run(self.root)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("plugins/llms-docs/skills/link/SKILL.md: `Bash`", r.stderr)

    def test_symlink_within_scope_stays_covered(self) -> None:
        self.skill(ALLOWED_REL, "allowed-tools:\n  - Bash\n")
        link = self.root / "plugins/llms-docs/skills/alias"
        link.symlink_to("researching-ai-sdk", target_is_directory=True)
        r = _run(self.root)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_scope_does_not_cover_other_plugins(self) -> None:
        self.skill(ALLOWED_REL, "allowed-tools:\n  - Bash\n")
        for rel in (
            "plugins/llms-docs2/skills/a/SKILL.md",
            "plugins/xllms-docs/skills/a/SKILL.md",
            "plugins/other/skills/a/SKILL.md",
        ):
            with self.subTest(rel):
                self.skill(rel, "allowed-tools:\n  - Bash\n")
                r = _run(self.root)
                self.assertEqual(r.returncode, 1)
                self.assertIn(f"{rel}: `Bash`", r.stderr)
                (self.root / rel).unlink()

    def test_codex_pr_review_grant_stays_per_skill(self) -> None:
        self.skill(ALLOWED_REL, "allowed-tools:\n  - Bash\n")
        self.skill(CODEX_REL, "allowed-tools:\n  - Bash\n")
        r = _run(self.root)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.skill("plugins/codex-pr-review/skills/other/SKILL.md", "allowed-tools:\n  - Bash\n")
        r = _run(self.root)
        self.assertEqual(r.returncode, 1)
        self.assertIn("plugins/codex-pr-review/skills/other/SKILL.md", r.stderr)

    def test_stale_codex_entry_fails(self) -> None:
        self.skill(ALLOWED_REL, "allowed-tools:\n  - Bash\n")
        self.skill(CODEX_REL, "allowed-tools:\n  - Read\n")
        r = _run(self.root)
        self.assertEqual(r.returncode, 1)
        self.assertIn(f"{CODEX_REL}: ALLOWLIST", r.stderr)

    def test_missing_allowlisted_skill_is_skipped_under_explicit_root(self) -> None:
        self.ok_skill()
        r = _run(self.root)
        self.assertEqual(r.returncode, 0, r.stderr)


class RealRepo(unittest.TestCase):
    def test_repo_passes(self) -> None:
        r = _run(REPO_ROOT)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)


if __name__ == "__main__":
    unittest.main()
