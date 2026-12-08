"""metrics.py: テキスト → 数値メトリクスのテスト。"""
from __future__ import annotations

import subprocess
import sys
import time
import unittest
import warnings
from dataclasses import dataclass
from pathlib import Path
from unittest import mock

import _testutil  # noqa: F401

import metrics


@dataclass
class _FakeLoaded:
    text: str
    lines: list[str]


def _loaded(text: str) -> _FakeLoaded:
    return _FakeLoaded(text=text, lines=text.splitlines())


class TestComputeEmptyFile(unittest.TestCase):
    def test_empty_file_no_zero_division(self):
        result = metrics.compute(_loaded(""), "python", Path("/repo/empty.py"))
        self.assertEqual(result.line_count, 0)
        self.assertEqual(result.def_count, 0)
        self.assertEqual(result.import_category_count, 0)
        self.assertEqual(result.import_categories, ())
        self.assertEqual(result.control_flow_density, 0.0)


class TestCountDefsPython(unittest.TestCase):
    def test_ast_counts_top_level_defs(self):
        text = "def a():\n    pass\n\ndef b():\n    pass\n\nclass C:\n    pass\n"
        self.assertEqual(metrics.count_defs_python(text), 3)

    def test_ast_counts_nested_methods(self):
        text = (
            "class Outer:\n"
            "    def method_a(self):\n"
            "        def inner():\n"
            "            pass\n"
            "        return inner\n"
            "\n"
            "    async def method_b(self):\n"
            "        pass\n"
        )
        # Outer(class) + method_a + inner + method_b = 4
        self.assertEqual(metrics.count_defs_python(text), 4)

    def test_syntax_error_returns_none(self):
        self.assertIsNone(metrics.count_defs_python("def a(:\n  pass"))

    def test_compute_falls_back_to_regex_on_syntax_error(self):
        text = "def a(:\n  pass\ndef b():\n  pass\n"
        result = metrics.compute(_loaded(text), "python", Path("/repo/broken.py"))
        # regex フォールバック: 行頭 "def " にマッチする行数
        self.assertEqual(result.def_count, 2)


class TestCountDefsPythonSyntaxWarnings(unittest.TestCase):
    def test_invalid_escape_sequences_do_not_leak_syntax_warning(self):
        # 無効なエスケープシーケンス ("\d" 等) を含む文字列リテラルは、
        # ast.parse() が SyntaxWarning を出す (Python 3.12+)。debounce で
        # 抑制される場合も含め毎回の判定で発生するため、stderr を汚さないよう
        # count_defs_python 内で抑制することを固定する。
        text = "\n".join(f'x{i} = "\\d+"' for i in range(50)) + "\n"
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            metrics.count_defs_python(text)
        syntax_warnings = [w for w in caught if issubclass(w.category, SyntaxWarning)]
        self.assertEqual(syntax_warnings, [])

    def test_invalid_escape_sequences_still_parse_correctly(self):
        # 警告の抑制が解析結果自体に影響しないことを確認する。
        text = 'def a():\n    x = "\\d+"\n    return x\n'
        self.assertEqual(metrics.count_defs_python(text), 1)


class TestCountDefsGenericExtended(unittest.TestCase):
    """0.4.0 で追加した定義形。旧版はいずれも 0 と数えていた。"""

    def _defs(self, text: str, language: str, name: str) -> int:
        return metrics.compute(_loaded(text), language, Path(f"/repo/{name}")).def_count

    def test_es_module_forms(self):
        text = (
            "export function a() {}\n"
            "export default function b() {}\n"
            "async function c() {}\n"
            "export async function d() {}\n"
            "export class E {}\n"
            "export interface F {}\n"
            "type G = { x: number };\n"
            "export type H = G;\n"
            "declare function i(): void;\n"
        )
        self.assertEqual(self._defs(text, "typescript", "foo.ts"), 9)

    def test_arrow_function_assignment(self):
        text = (
            "const a = (x) => x;\n"
            "export const b = async (x) => x;\n"
            "let c = x => x;\n"
            "var d = () => {};\n"
            "const e: Handler = (req, res) => {};\n"
        )
        self.assertEqual(self._defs(text, "typescript", "foo.ts"), 5)

    def test_arrow_as_callback_argument_not_counted(self):
        # `=` の右辺最上位が矢印であることを要求しないと、アロー関数を引数に
        # 取る呼び出しまで定義として数えてしまう。
        text = (
            "const total = arr.reduce((acc, x) => acc + x, 0);\n"
            "const found = list.find((item) => item.id === id);\n"
            "const wrapped = wrap(() => run());\n"
        )
        self.assertEqual(self._defs(text, "typescript", "foo.ts"), 0)

    def test_arrow_function_with_a_return_type_annotation(self):
        # `=>` の直前に戻り型注釈があるアロー関数。TypeScript では主流の書き方
        # なのに旧版はパラメータ括弧の直後に `=>` を要求していたため 1 件も
        # 数えていなかった (マージ前レビューの指摘)。
        text = (
            "const parse = (x: Input): Output => x;\n"
            "export const load = async (id: string): Promise<Row | null> => null;\n"
            "const pick = (rows: Row[]): Record<string, number> => ({});\n"
            "const identity = <T,>(x: T): T => x;\n"
        )
        self.assertEqual(self._defs(text, "typescript", "foo.ts"), 4)

    def test_return_type_annotation_does_not_widen_the_arrow_rule(self):
        # 戻り型注釈を許しても、アロー関数を引数に取る呼び出し・三項演算子・
        # オブジェクトリテラルのプロパティは数えない (床テスト)。
        text = (
            "const total = arr.reduce((acc: number, x: number): number => acc + x, 0);\n"
            "const label = cond ? (a) : (b);\n"
            "const m = new Map<string, number>();\n"
            "const cb = { onDone: (x: T): void => run(x) };\n"
        )
        self.assertEqual(self._defs(text, "typescript", "foo.ts"), 0)

    def test_rust_and_kotlin_forms(self):
        rust = (
            "pub fn a() {}\n"
            "fn b() {}\n"
            "pub(crate) fn c() {}\n"
            "impl Trait for S {}\n"
            "trait T {}\n"
            "pub struct S {}\n"
        )
        self.assertEqual(self._defs(rust, "rust", "foo.rs"), 6)
        kotlin = "fun a() {}\nobject B {}\nabstract class C {}\n"
        self.assertEqual(self._defs(kotlin, "kotlin", "Foo.kt"), 3)

    def test_object_literal_property_names_not_counted(self):
        # `type` / `enum` / `class` はオブジェクトリテラル・インタフェースの
        # プロパティ名として頻出する。数えると宣言の少ないデータ定義ファイルで
        # def_count が水増しされる (実コーパスで観測)。
        text = (
            "export const actions = [\n"
            "  { type: 'a', enum: 1, class: 'x' },\n"
            "  { type: 'b', enum: 2, class: 'y' },\n"
            "];\n"
            "interface Shape {\n"
            "  type: string;\n"
            "  enum?: string[];\n"
            "}\n"
        )
        # `export const actions = [` はアロー関数ではないので 0、
        # `interface Shape {` のみが定義。
        self.assertEqual(self._defs(text, "typescript", "foo.ts"), 1)

    def test_keyword_used_as_identifier_not_counted(self):
        # 行頭のキーワードでも、直後が `.` / `(` / `[` なら宣言ではなく
        # 「同じ綴りの識別子」を使っているだけ (マージ前レビューの指摘)。
        text = (
            "object.keys(x);\n"
            "impl.run();\n"
            "type(x);\n"
            "fun(x);\n"
            "class[0].render();\n"
        )
        self.assertEqual(self._defs(text, "typescript", "foo.ts"), 0)

    def test_go_type_literals_still_counted(self):
        # `interface{}` / `struct{}` は `{` が続くので上の否定先読みに掛からず、
        # 従来どおり数える (床テスト)。
        text = "interface{}\nstruct{}\n"
        self.assertEqual(self._defs(text, "go", "foo.go"), 2)

    def test_original_keywords_still_counted(self):
        # 旧版が数えていた形を落としていないこと (床テスト)。
        text = (
            "function foo() {}\n"
            "class Bar {}\n"
            "interface Baz {}\n"
            "struct Qux {}\n"
            "enum Quux {}\n"
            "func corge() {}\n"
            "def grault():\n"
        )
        self.assertEqual(self._defs(text, "go", "foo.go"), 7)


def _go_source(methods: int, body: int) -> str:
    """``type Server`` + 3 行の ``New`` + レシーバ付きメソッド ``methods`` 個。"""
    out = [
        "package server",
        "",
        "type Server struct{ n int }",
        "",
        "func New() *Server {",
        "\treturn &Server{}",
        "}",
        "",
    ]
    for i in range(methods):
        out.append(f"func (s *Server) Handle{i}(x int) int {{")
        out.append(f"\tif x > {i} {{")
        out.append("\t\treturn x")
        out.append("\t}")
        for j in range(body):
            out.append(f"\ts.n += {j}")
        out.append("\treturn 0")
        out.append("}")
        out.append("")
    return "\n".join(out) + "\n"


class TestGoReceiverMethods(unittest.TestCase):
    """0.6.5: Go のレシーバ付きメソッドを定義に数える。

    旧版は ``_DEF_KEYWORDS_RE`` の否定先読み (``func`` の直後の ``(``) で
    メソッド宣言をすべて弾き、def_count に 1 件も入れていなかった。
    """

    def _defs(self, text: str) -> int:
        return metrics.compute(_loaded(text), "go", Path("/repo/server.go")).def_count

    def test_receiver_methods_are_counted(self):
        # type Server + New + メソッド 3 個
        self.assertEqual(self._defs(_go_source(3, 2)), 5)

    def test_receiver_forms(self):
        cases = {
            "pointer receiver": "func (s *Server) Handle(x int) {}\n",
            "value receiver": "func (s Server) Name() string {}\n",
            "unnamed receiver": "func (Server) Name() string {}\n",
            "generic receiver": "func (s *Stack[T]) Push(v T) {}\n",
            "no space after func": "func(s *Server) Handle(x int) {}\n",
            "space before params": "func (s *Server) Handle (x int) {}\n",
            "type parameter bracket": "func (s *Server) Map[U any](x U) {}\n",
        }
        for label, text in cases.items():
            with self.subTest(label):
                self.assertEqual(self._defs(text), 1)

    def test_function_literals_and_comments_are_not_counted(self):
        # 数えすぎを足さない (床テスト)。
        cases = {
            "literal at column 0": "func(w http.ResponseWriter, r *http.Request) {\n",
            "literal with result type": "func(x int) int {\n",
            "literal with tuple result": "func(x int) (int, error) {\n",
            "indented literal with generic result": "\tfunc(x int) List[int] {\n",
            "indented method form": "\tfunc (s *Server) Handle(x int) {}\n",
            "comment": "// func (s *Server) Handle(x int) {}\n",
            "receiver without a name after it": "func (s *Server) {\n",
            "empty receiver": "func () name(x int) {}\n",
            "go statement": "go func(x int) Run(x)\n",
        }
        for label, text in cases.items():
            with self.subTest(label):
                self.assertEqual(self._defs(text), 0)

    def test_methods_bound_the_span_of_the_preceding_function(self):
        lines = _go_source(30, 10).splitlines()
        defs = metrics._top_level_defs_generic(lines)
        names = [d.name for d in defs]
        self.assertIn("New", names)
        new = defs[names.index("New")]
        # New は 3 行の関数。旧版は後続の 30 メソッドを飲み込み 400 行超になった。
        self.assertEqual(new.span, 4)
        self.assertEqual(names[names.index("New") + 1], "Handle0")

    def test_method_name_is_not_taken_from_the_parameters(self):
        lines = ["func (s *Server) Use(fn Handler) {", "}", ""]
        defs = metrics._top_level_defs_generic(lines)
        self.assertEqual([d.name for d in defs], ["Use"])


class TestWrappedArrowFunctions(unittest.TestCase):
    """0.6.7: 仮引数を折り返したアロー関数を定義に数える。

    旧版は仮引数の括弧が 1 行の中で閉じることを求め、Prettier が折り返した
    ``export const f = async (\\n  db,\\n): T => {`` を 1 件も数えなかった。
    """

    def _defs(self, text: str) -> int:
        return metrics.compute(_loaded(text), "typescript", Path("/repo/ops.ts")).def_count

    def test_wrapped_forms_are_counted(self):
        cases = {
            "async with return type": (
                "export const f = async (\n  db: D1Database,\n  id: number,\n"
                "): Promise<number> => {\n};\n"
            ),
            "plain": "const f = (\n  a,\n  b,\n) => a + b;\n",
            "let": "let f = (\n  a: string,\n) => {\n};\n",
            "var": "var f = (\n  a,\n) => a;\n",
            "typed variable": "export const h: Handler = async (\n  req,\n  res,\n) => {\n};\n",
            "generic": "export const id = <T,>(\n  x: T,\n): T => x;\n",
            "function type parameter": (
                "export const run = (\n  cb: (x: number) => void,\n): void => {\n};\n"
            ),
            "wrapped function type parameter": (
                "export const run = (\n  cb: (\n    x: number,\n  ) => void,\n): void => {\n};\n"
            ),
            "no parameters": "export const f = async (\n): Promise<void> => {\n};\n",
            "trailing spaces after the paren": "const f = (  \n  a,\n) => a;\n",
            "no space before the arrow": "const f = (\n  a,\n)=> a;\n",
            "generic return type": (
                "export const f = (\n  a: string,\n): Record<string, number> => ({});\n"
            ),
        }
        for label, text in cases.items():
            with self.subTest(label):
                self.assertEqual(self._defs(text), 1)

    def test_expressions_and_unsupported_forms_are_not_counted(self):
        # 数えすぎを足さない (床テスト)。曖昧な形は数えない側に倒す。
        cases = {
            "parenthesized expression": "const total = (\n  a + b\n) * 2;\n",
            "expression then an unrelated arrow": (
                "const x = (\n  1\n);\nitems.map((\n  item\n) => item.id);\n"
            ),
            "call": "const cb = useCallback(\n  () => {},\n  [],\n);\n",
            # 対応する閉じ括弧の後ろは見ない (後ろにある別の `) =>` で数えない)
            "ternary between arrows": "const pick = (\n  isProd\n) ? (\n  req\n) => prod(req) : dev;\n",
            "jsx": "const el = (\n  <div>\n    {items.map((i) => i)}\n  </div>\n);\n",
            "object return type": "export const f = (\n  a: string,\n): { a: number } => ({ a: 1 });\n",
            "function return type": (
                "export const f = (\n  a: string,\n): ((x: number) => void) => () => {};\n"
            ),
            "close after content on the same line": "export const f = (\n  a) => a;\n",
            "close after a nested type on the same line": (
                "export const f = (\n  cb: (\n  ) => void) => cb;\n"
            ),
            "unterminated": "export const f = (\n  a,\n  b,\n",
            "string with a paren in a default value": (
                "export const f = (\n  a = ')',\n  b,\n) => a;\n"
            ),
            "comment after the paren": "export const f = ( // params\n  a,\n) => a;\n",
        }
        for label, text in cases.items():
            with self.subTest(label):
                self.assertEqual(self._defs(text), 0)

    def test_closing_paren_search_is_bounded(self):
        # 行数は定数から導出せず固定する (定数を動かす mutation を検出するため)。
        self.assertLess(metrics._WRAPPED_ARROW_MAX_LINES, 60)
        self.assertGreater(metrics._WRAPPED_ARROW_MAX_LINES, 25)
        for params, expected in ((25, 1), (60, 0)):
            with self.subTest(params=params):
                text = "export const f = (\n" + "".join(
                    f"  a{i},\n" for i in range(params)
                ) + ") => a0;\n"
                self.assertEqual(self._defs(text), expected)

    def test_bracket_profile(self):
        cases = {
            "only opening": ("  cb: (", "(", ")", (1, 0)),
            "balanced": ("()()", "(", ")", (0, 0)),
            "closing first": ("  ), x) => 1", "(", ")", (-2, -2)),
            "dips then rises": (")(", "(", ")", (0, -1)),
            "no parens": ("  a,", "(", ")", (0, 0)),
            "braces are not parens": ("}: P = {},", "(", ")", (0, 0)),
            "brace close then open": ("}: P) => {", "{", "}", (0, -1)),
            "only opening brace": ("  a: {", "{", "}", (1, 0)),
            "closing braces": ("}})", "{", "}", (-2, -2)),
            "parens are not braces": ("  ), x) => 1", "{", "}", (0, 0)),
        }
        for label, (line, opener, closer, expected) in cases.items():
            with self.subTest(label):
                self.assertEqual(metrics._bracket_profile(line, opener, closer), expected)

    def test_each_line_is_profiled_once(self):
        # 開き行が続くと同じ行を何度も見る。行ごとの括弧の数え直しを覚えて
        # 使い回さないと、2MB の括弧の行で 1 ファイル 2 秒かかった。``(`` と
        # ``({`` は別々に覚えるので、両方が続く入力では 1 行を高々 2 回数える。
        inputs = {
            "paren": (["const a = ("] * 30 + ["()" * 1000], 1),
            "brace": (["const a = ({"] * 30 + ["{}" * 1000], 1),
            "both": (["const a = (", "const b = ({"] * 15 + ["({})" * 1000], 2),
            # 型注釈の ``}: {`` の後ろも同じ記録で読み進める (0.6.9)
            "brace with annotations": (["const a = ({", "}: {"] * 15 + ["{}" * 1000], 1),
        }
        real = metrics._bracket_profile
        for name, (lines, per_line) in inputs.items():
            for label, call in (
                ("count", metrics._count_defs_generic),
                ("top level", metrics._top_level_defs_generic),
            ):
                with self.subTest(name=name, call=label):
                    calls: list[tuple[str, str]] = []

                    def counting(line, opener, closer, calls=calls):
                        calls.append((opener, line))
                        return real(line, opener, closer)

                    with mock.patch.object(metrics, "_bracket_profile", counting):
                        call(lines)
                    self.assertGreater(len(calls), 0)
                    self.assertLessEqual(len(calls), per_line * len(lines))

    def test_top_level_defs_list_wrapped_arrows(self):
        text = (
            "export const first = async (\n  a: number,\n): Promise<number> => {\n"
            "  return a;\n};\n"
            "export const second = (\n  b: string,\n) => b;\n"
            "function inner() {\n  const nested = (\n    c,\n  ) => c;\n}\n"
        )
        defs = metrics._top_level_defs_generic(text.splitlines())
        self.assertEqual(
            [(d.name, d.start_line, d.span) for d in defs],
            [("first", 1, 5), ("second", 6, 3), ("inner", 9, 5)],
        )


class TestHuggedObjectParameterArrows(unittest.TestCase):
    """0.6.8: オブジェクト引数 1 個を括弧に寄せたアロー関数を定義に数える。

    React のコンポーネントを Prettier で整形した普通の形
    (``export const C = ({\\n  a,\\n}: Props) => {``)。旧版は開き行の末尾に
    ``(`` だけを求め、``({`` で終わる行を 1 件も数えなかった。
    """

    def _defs(self, text: str) -> int:
        return metrics.compute(_loaded(text), "typescript", Path("/repo/Card.tsx")).def_count

    def test_hugged_forms_are_counted(self):
        cases = {
            "typed": "export const C = ({\n  a,\n  b,\n}: Props) => {\n};\n",
            "untyped": "const C = ({\n  a,\n}) => {\n};\n",
            "async": "export const load = async ({\n  id,\n}: Args) => {\n};\n",
            "default values inside": (
                'export const Button = ({\n  label,\n  variant = "primary",\n'
                "  onClick = () => {},\n  style = {},\n}: ButtonProps) => {\n};\n"
            ),
            "multi-line default inside": (
                "const C = ({\n  onClick = () => {\n    run();\n  },\n}: Props) => {\n};\n"
            ),
            "nested destructuring": (
                "const C = ({\n  a: { b },\n  c: {\n    d,\n  },\n}: Props) => {\n};\n"
            ),
            "typed parameter default": "const C = ({\n  a,\n}: Props = {}) => {\n};\n",
            "untyped parameter default": "const C = ({\n  a,\n} = {}) => {\n};\n",
            "identifier parameter default": "const C = ({\n  a,\n} = defaults) => {\n};\n",
            "return type": "export const C = ({\n  a,\n}: Props): JSX.Element => {\n};\n",
            "generic": "export const List = <T,>({\n  items,\n}: ListProps<T>) => {\n};\n",
            "typed variable": "export const C: FC<Props> = ({\n  a,\n}) => {\n};\n",
            "let": "let C = ({\n  a,\n}: Props) => a;\n",
            "generic annotation": 'const C = ({\n  a,\n}: ComponentProps<"button">) => a;\n',
            "trailing spaces after the brace": "const C = ({  \n  a,\n}) => a;\n",
            "body on the next line": "const C = ({\n  a,\n}: Props) =>\n  a;\n",
        }
        for label, text in cases.items():
            with self.subTest(label):
                self.assertEqual(self._defs(text), 1)

    def test_expressions_and_unsupported_forms_are_not_counted(self):
        # 数えすぎを足さない (床テスト)。曖昧な形は数えない側に倒す。
        cases = {
            "object expression": "const x = ({\n  a: 1,\n});\n",
            "member of an object expression": "const x = ({\n  a: 1,\n}).a;\n",
            "type assertion": "const x = ({\n  a: 1,\n}) as Config;\n",
            "satisfies": "const x = ({\n  a: 1,\n}) satisfies Config;\n",
            "ternary": "const x = ({\n  a,\n}) ? 1 : 2;\n",
            "call": "const x = useMemo(() => ({\n  a,\n}), [a]);\n",
            "close after content on the same line": "const C = ({\n  a }: Props) => a;\n",
            "string with a brace in a default value": (
                "const C = ({\n  a = '}',\n}: Props) => a;\n"
            ),
            "comment after the brace": "const C = ({ // props\n  a,\n}: Props) => a;\n",
            "unterminated": "const C = ({\n  a,\n  b,\n",
            "intersection with an object type": (
                "const C = ({\n  a,\n}: Props & { b: 1 }) => a;\n"
            ),
            "non-empty default object": "const C = ({\n  a,\n}: Props = { a: 1 }) => a;\n",
            "call as the default": "const C = ({\n  a,\n} = make()) => a;\n",
        }
        for label, text in cases.items():
            with self.subTest(label):
                self.assertEqual(self._defs(text), 0)

    def test_closing_brace_search_is_bounded(self):
        # 上限は ``(`` の形と同じ定数 (``TestWrappedArrowFunctions`` が値を固定)。
        for props, expected in ((25, 1), (60, 0)):
            with self.subTest(props=props):
                text = "export const C = ({\n" + "".join(
                    f"  a{i},\n" for i in range(props)
                ) + "}: Props) => a0;\n"
                self.assertEqual(self._defs(text), expected)

    def test_paren_and_brace_profiles_are_kept_apart(self):
        # 文字列の中の括弧で、先の行の判定が閉じを見つけられずに後ろの開き行の
        # 範囲まで数える入力。``(`` と ``{`` の数え方を 1 つの記録に混ぜると、
        # 後ろの開き行が前の判定の数え方を使い、閉じの位置を誤る。
        cases = {
            "paren scan first": (
                'const label = (\n  "(" + name\n);\n'
                'export const C = ({\n  a = ")",\n}: Props) => {\n};\n'
            ),
            "brace scan first": (
                'const theme = ({\n  open: "{",\n});\n'
                'export const g = (\n  a = "}",\n) => a;\n'
            ),
        }
        for label, text in cases.items():
            with self.subTest(label):
                self.assertEqual(self._defs(text), 1)

    def test_top_level_defs_list_hugged_arrows(self):
        text = (
            "export const Card = ({\n  title,\n}: CardProps) => {\n  return title;\n};\n"
            "const styles = ({\n  root: 1,\n});\n"
            "export const List = async ({\n  items,\n} = {}) => items;\n"
        )
        defs = metrics._top_level_defs_generic(text.splitlines())
        self.assertEqual(
            [(d.name, d.start_line, d.span) for d in defs],
            [("Card", 1, 8), ("List", 9, 3)],
        )


class TestObjectTypeAnnotatedHuggedArrows(unittest.TestCase):
    """0.6.9: 分割代入に複数行のオブジェクト型注釈が付く形も定義に数える。

    ``export const C = ({\\n  a,\\n}: {\\n  a: string;\\n}) => {``。0.6.8 は
    波括弧の深さが最初に 0 に戻る ``}: {`` の行で判定を終え、数えなかった。
    """

    def _defs(self, text: str) -> int:
        return metrics.compute(_loaded(text), "typescript", Path("/repo/Card.tsx")).def_count

    def test_annotated_forms_are_counted(self):
        cases = {
            "ticket example": (
                "export const Card = ({\n  title,\n  body,\n}: {\n  title: string;\n"
                "  body: string;\n}) => {\n};\n"
            ),
            "one property": "const C = ({\n  a,\n}: {\n  a: string;\n}) => a;\n",
            "return type": "const C = ({\n  a,\n}: {\n  a: string;\n}): JSX.Element => {\n};\n",
            "array return type": "const f = ({\n  a,\n}: {\n  a: string;\n}): Row[] => {\n};\n",
            "nested object type": (
                "const C = ({\n  a,\n}: {\n  a: {\n    b: string;\n  };\n}) => a;\n"
            ),
            "function type inside": (
                "const C = ({\n  onClick,\n}: {\n  onClick: () => void;\n}) => onClick;\n"
            ),
            "parameter default": "const C = ({\n  a,\n}: {\n  a?: string;\n} = {}) => a;\n",
            "spaces around the colon": "const C = ({\n  a,\n} : {\n  a: string;\n}) => a;\n",
            "trailing spaces": "const C = ({\n  a,\n}: {  \n  a: string;\n}) => a;\n",
            "async and generic": (
                "export const load = async <T,>({\n  id,\n}: {\n  id: T;\n}) => id;\n"
            ),
            "let": "let C = ({\n  a,\n}: {\n  a: string;\n}) => a;\n",
            "defaults inside the destructuring": (
                'const C = ({\n  a = "x",\n  b = {},\n}: {\n  a?: string;\n  b?: object;\n})'
                " => a;\n"
            ),
            "body on the next line": "const C = ({\n  a,\n}: {\n  a: string;\n}) =>\n  a;\n",
        }
        for label, text in cases.items():
            with self.subTest(label):
                self.assertEqual(self._defs(text), 1)

    def test_lookalikes_are_not_counted(self):
        # 数えすぎを足さない (床テスト)。``}: {`` を含むが定義ではない形と、
        # 拾わない側に倒している形。
        cases = {
            "object expression after the annotation": (
                "const x = ({\n  a,\n}: {\n  a: string;\n});\n"
            ),
            "member access after the annotation": (
                "const x = ({\n  a,\n}: {\n  a: string;\n}).a;\n"
            ),
            "type assertion after the annotation": (
                "const x = ({\n  a,\n}: {\n  a: string;\n}) as T;\n"
            ),
            "annotation never closes": "const C = ({\n  a,\n}: {\n  a: string;\n",
            "two annotations": (
                "const C = ({\n  a,\n}: {\n  a: string;\n}: {\n  b: string;\n}) => a;\n"
            ),
            "another annotation after the object type": (
                "const C = ({\n  a,\n}: {\n  a: string;\n}: Props) => a;\n"
            ),
            "another annotation after a space": (
                "const C = ({\n  a,\n}: {\n  a: string;\n} : Props) => a;\n"
            ),
            "content after the brace":"const C = ({\n  a,\n}: { a: string;\n}) => a;\n",
            "intersection after the annotation": (
                "const C = ({\n  a,\n}: {\n  a: string;\n} & Props) => a;\n"
            ),
            "intersection before the annotation": (
                "const C = ({\n  a,\n}: Props & {\n  a: string;\n}) => a;\n"
            ),
            "line comment": "const C = ({\n  a,\n  // }: {\n  b,\n}) => a;\n",
            "block comment": "const C = ({\n  a,\n  /*\n   * }: {\n   */\n}) => a;\n",
            "template literal": "const C = ({\n  a = `x}: {`,\n}) => a;\n",
            "object literal value": "const x = ({\n  a: {\n  }: {\n  },\n});\n",
            "call argument": "run(({\n  a,\n}: {\n  a: string;\n}) => a);\n",
        }
        for label, text in cases.items():
            with self.subTest(label):
                self.assertEqual(self._defs(text), 0)

    def test_function_type_declaration_is_counted_once(self):
        # 関数型の宣言は ``type`` の行で 1 件。型注釈の閉じ行を別の定義に数えない。
        text = "type P = ({\n  a,\n}: {\n  a: string;\n}) => void;\n"
        self.assertEqual(self._defs(text), 1)

    def test_search_is_bounded_including_the_annotation(self):
        # 読む範囲は開き行から ``_WRAPPED_ARROW_MAX_LINES`` 行 (型注釈の行も数える)。
        limit = metrics._WRAPPED_ARROW_MAX_LINES
        for props, expected in ((limit - 3, 1), (limit - 2, 0)):
            with self.subTest(props=props):
                text = (
                    "export const C = ({\n  a,\n}: {\n"
                    + "".join(f"  a{i}: string;\n" for i in range(props))
                    + "}) => a;\n"
                )
                self.assertEqual(self._defs(text), expected)

    def test_opens_object_type_annotation(self):
        cases = {
            "}: {": True,
            "} : {": True,
            "}:{": True,
            "}: {   ": True,
            "}: { a: string;": False,
            "}: Props & {": False,
            "} {": False,
            "}, {": False,
            "}; {": False,
            "}: {}": False,
            "x: {": False,
            "// }: {": False,
            "": False,
        }
        for body, expected in cases.items():
            with self.subTest(body=body):
                self.assertIs(metrics._opens_object_type_annotation(body), expected)

    def test_top_level_defs_list_annotated_arrows(self):
        text = (
            "export const Card = ({\n  title,\n}: {\n  title: string;\n}) => {\n"
            "  return title;\n};\n"
            "export const List = ({\n  items,\n}: Props) => items;\n"
        )
        defs = metrics._top_level_defs_generic(text.splitlines())
        self.assertEqual(
            [(d.name, d.start_line, d.span) for d in defs],
            [("Card", 1, 7), ("List", 8, 3)],
        )


class TestArrowPatternsAreLinear(unittest.TestCase):
    """定義の判定が、長い空白の続く行で空白の長さの 2 乗の時間にならない (0.6.8)。

    戻り型注釈の字面は空白も含むので、注釈の後ろにも ``\\s*`` を置く書き方
    (0.6.7 まで) では、``=>`` の無い行の照合が 2 乗になった (空白 8,000 個で
    0.04 秒、2MB の行なら推定 40 分)。定義キーワードの直後の否定先読み
    (``\\s*\\??\\s*:``) も、``?`` の無い行で ``\\s*`` が 2 つ並んで同じ 2 乗に
    なった。hook の時間切れは 5 秒。線形なら下の幅で 1 ミリ秒前後、2 乗なら
    数秒かかる。
    """

    WIDTH = 60_000
    BUDGET_SECONDS = 0.5

    def test_long_whitespace_tails(self):
        pad = " " * self.WIDTH
        cases = {
            "one-line arrow": ["const f = (x):" + pad],
            "wrapped close": ["const f = (", "):" + pad],
            "wrapped close with a space": ["const f = (", ") :" + pad],
            "hugged close with a type": ["const f = ({", "}:" + pad],
            "hugged close with a default": ["const f = ({", "} =" + pad],
            "hugged close after the brace": ["const f = ({", "}" + pad],
            "hugged close after the paren": ["const f = ({", "}):" + pad],
        }
        for label, lines in cases.items():
            with self.subTest(label):
                start = time.perf_counter()
                count = metrics._count_defs_generic(lines)
                elapsed = time.perf_counter() - start
                self.assertEqual(count, 0)
                self.assertLess(elapsed, self.BUDGET_SECONDS)

    def test_long_whitespace_after_a_def_keyword(self):
        # 定義キーワードの後ろに空白が長く続き、``:`` の無い行。どれも定義として
        # 数える行なので、上の ``count == 0`` の表には混ぜない。
        pad = " " * self.WIDTH
        cases = {
            "class": ["class" + pad],
            "type": ["type" + pad],
            "def": ["def" + pad],
            "function then a name": ["function" + pad + "x"],
            "class with tabs": ["class" + "\t" * self.WIDTH],
            "export type then a name": ["export type" + pad + "x"],
        }
        for label, lines in cases.items():
            with self.subTest(label):
                start = time.perf_counter()
                count = metrics._count_defs_generic(lines)
                elapsed = time.perf_counter() - start
                self.assertEqual(count, 1)
                self.assertLess(elapsed, self.BUDGET_SECONDS)

    def test_property_names_stay_excluded_after_long_whitespace(self):
        # 否定先読みを書き換えても、``:`` / ``?:`` が続くプロパティ名は数えない
        # (空白が ``?`` の前・後・両方にある形と、空白の無い形)。
        pad = " " * 50
        cases = {
            "colon": ("type" + pad + ": string;", 0),
            "space before and after the question mark": (
                "type" + pad + "?" + pad + ": string;",
                0,
            ),
            "space before the question mark": ("type" + pad + "?: string;", 0),
            "space after the question mark": ("enum?" + pad + ": string[];", 0),
            "no space": ("class?: string;", 0),
            "declaration": ("type Foo = string;", 1),
            "question mark without a colon": ("type" + pad + "?", 1),
        }
        for label, (line, expected) in cases.items():
            with self.subTest(label):
                self.assertEqual(metrics._count_defs_generic([line]), expected)


class TestImportCategories(unittest.TestCase):
    def test_multiple_categories_detected(self):
        text = "\n".join(
            [
                "import requests",
                "import logging",
                "from django.contrib.auth import authenticate",
                "import react",
                "x = 1",
            ]
        )
        result = metrics.compute(_loaded(text), "python", Path("/repo/foo.py"))
        self.assertEqual(result.import_category_count, 4)
        self.assertEqual(
            set(result.import_categories), {"network", "ui", "logging", "auth"}
        )

    def test_no_import_lines_zero_categories(self):
        text = "x = 1\ny = 2\n"
        result = metrics.compute(_loaded(text), "python", Path("/repo/foo.py"))
        self.assertEqual(result.import_category_count, 0)

    def test_login_does_not_false_positive_logging(self):
        text = "from django.contrib.auth import login\n"
        result = metrics.compute(_loaded(text), "python", Path("/repo/foo.py"))
        self.assertNotIn("logging", result.import_categories)
        self.assertIn("auth", result.import_categories)


class TestImportModuleSamples(unittest.TestCase):
    """0.5.0: カテゴリを立てた語を表示用に採取する (判定値は変えない)。"""

    def test_modules_recorded_per_category(self):
        text = "\n".join(
            [
                "import requests",
                "import urllib",
                "from pathlib import Path",
                "import shutil",
            ]
        )
        result = metrics.compute(_loaded(text), "python", Path("/repo/foo.py"))
        self.assertEqual(
            dict(result.import_modules),
            {"network": ("requests", "urllib"), "filesystem": ("pathlib", "shutil")},
        )

    def test_module_order_matches_import_categories(self):
        text = "import logging\nimport requests\n"
        result = metrics.compute(_loaded(text), "python", Path("/repo/foo.py"))
        self.assertEqual(
            tuple(category for category, _ in result.import_modules),
            result.import_categories,
        )

    def test_quoted_keywords_are_shown_without_quotes(self):
        text = "const fs = require('fs')\n"
        result = metrics.compute(_loaded(text), "javascript", Path("/repo/foo.js"))
        self.assertEqual(dict(result.import_modules)["filesystem"], ("fs",))

    def test_duplicate_modules_are_recorded_once(self):
        text = "import requests\nimport requests\n"
        result = metrics.compute(_loaded(text), "python", Path("/repo/foo.py"))
        self.assertEqual(dict(result.import_modules)["network"], ("requests",))

    def test_samples_are_capped_per_category(self):
        text = "\n".join(
            f"import {name}"
            for name in ("http", "https", "fetch", "axios", "requests", "socket", "grpc")
        )
        result = metrics.compute(_loaded(text), "python", Path("/repo/foo.py"))
        self.assertEqual(
            len(dict(result.import_modules)["network"]), metrics.IMPORT_MODULE_SAMPLE_CAP
        )
        # 採取上限はカテゴリ判定に影響しない。
        self.assertEqual(result.import_category_count, 1)

    def test_samples_are_capped_within_a_single_line(self):
        # 1 行に上限を超える語が並ぶ形 (``import a, b, c, …``)。行をまたぐ上限
        # 判定だけでは足りず、行内の採取も打ち切る必要がある。
        text = "import http, https, fetch, axios, requests, socket, grpc\n"
        result = metrics.compute(_loaded(text), "python", Path("/repo/foo.py"))
        self.assertEqual(
            len(dict(result.import_modules)["network"]), metrics.IMPORT_MODULE_SAMPLE_CAP
        )

    def test_no_imports_yields_no_modules(self):
        result = metrics.compute(_loaded("x = 1\n"), "python", Path("/repo/foo.py"))
        self.assertEqual(result.import_modules, ())


class TestTopLevelDefs(unittest.TestCase):
    """0.5.0: メモに分割候補の境界を示すためのトップレベル定義一覧。"""

    def test_python_defs_use_exact_ast_spans(self):
        text = "\n".join(
            [
                "import os",
                "",
                "def parse(line):",
                "    if line:",
                "        return line",
                "    return None",
                "",
                "class Writer:",
                "    def write(self):",
                "        return 1",
                "",
            ]
        )
        result = metrics.compute(_loaded(text), "python", Path("/repo/foo.py"))
        self.assertEqual(
            [(d.name, d.start_line, d.span) for d in result.top_level_defs],
            [("parse", 3, 4), ("Writer", 8, 3)],
        )

    def test_python_nested_defs_are_not_listed(self):
        text = "def outer():\n    def inner():\n        return 1\n    return inner\n"
        result = metrics.compute(_loaded(text), "python", Path("/repo/foo.py"))
        self.assertEqual([d.name for d in result.top_level_defs], ["outer"])
        # 件数シグナル (def_count) は従来どおりネストも数える。
        self.assertEqual(result.def_count, 2)

    def test_python_syntax_error_falls_back_to_the_regex_scan(self):
        text = "def broken(:\n    pass\n\ndef other():\n    pass\n"
        result = metrics.compute(_loaded(text), "python", Path("/repo/foo.py"))
        self.assertEqual([d.name for d in result.top_level_defs], ["broken", "other"])

    def test_generic_spans_reach_the_next_definition(self):
        text = "\n".join(
            [
                "function first() {",
                "  return 1;",
                "}",
                "",
                "class Second {",
                "}",
                "",
            ]
        )
        result = metrics.compute(_loaded(text), "javascript", Path("/repo/foo.js"))
        self.assertEqual(
            [(d.name, d.start_line, d.span) for d in result.top_level_defs],
            [("first", 1, 4), ("Second", 5, 2)],
        )

    def test_generic_anonymous_class_is_not_listed_as_extends(self):
        # ``export default class extends X`` は無名定義。キーワードの次の語
        # (``extends``) を名前として拾わない (マージ前レビューの指摘)。
        text = (
            "export default class extends React.Component {\n"
            "  render() {}\n"
            "}\n"
            "function named() {}\n"
        )
        result = metrics.compute(_loaded(text), "javascript", Path("/repo/foo.js"))
        self.assertEqual([d.name for d in result.top_level_defs], ["named"])

    def test_generic_arrow_assignment_name_is_taken_from_the_left_hand_side(self):
        text = "const buildIndex = (rows) => rows.length;\n"
        result = metrics.compute(_loaded(text), "typescript", Path("/repo/foo.ts"))
        self.assertEqual([d.name for d in result.top_level_defs], ["buildIndex"])

    def test_generic_indented_definitions_are_not_listed(self):
        # インデントされた定義行は「トップレベル」ではないので候補にしない
        # (分割単位にならない)。定義キーワードで始まる入れ子を使う — 定義行と
        # 認識されない行では、この絞り込みが効いているか確認できない。
        text = "class Outer {\n  function inner() {}\n}\n"
        result = metrics.compute(_loaded(text), "javascript", Path("/repo/foo.js"))
        self.assertEqual([d.name for d in result.top_level_defs], ["Outer"])

    def test_definition_count_is_capped(self):
        text = "".join(f"def f{i}():\n    pass\n" for i in range(metrics.TOP_LEVEL_DEF_CAP + 10))
        result = metrics.compute(_loaded(text), "python", Path("/repo/foo.py"))
        self.assertEqual(len(result.top_level_defs), metrics.TOP_LEVEL_DEF_CAP)

    def test_generic_cap_does_not_stretch_the_last_span(self):
        # 打ち切った最後の定義の span が「ファイル末尾まで」に伸びない
        # (1 件多く見てから切るため)。
        lines = []
        for i in range(metrics.TOP_LEVEL_DEF_CAP + 10):
            lines.append(f"function f{i}() {{}}")
        text = "\n".join(lines) + "\n" + "// tail\n" * 100
        result = metrics.compute(_loaded(text), "javascript", Path("/repo/foo.js"))
        self.assertEqual(len(result.top_level_defs), metrics.TOP_LEVEL_DEF_CAP)
        self.assertEqual(result.top_level_defs[-1].span, 1)

    def test_empty_file_has_no_defs(self):
        result = metrics.compute(_loaded(""), "python", Path("/repo/empty.py"))
        self.assertEqual(result.top_level_defs, ())


class TestImportExtractionExtended(unittest.TestCase):
    """0.4.0 で追加した import 形。旧版はいずれも 0 カテゴリだった。"""

    def _cats(self, text: str, language: str, name: str) -> set[str]:
        return set(
            metrics.compute(_loaded(text), language, Path(f"/repo/{name}")).import_categories
        )

    def test_commonjs_require(self):
        text = (
            "const fs = require('fs');\n"
            "const http = require('http');\n"
            "const winston = require('winston');\n"
            "const jwt = require('jsonwebtoken');\n"
        )
        self.assertEqual(
            self._cats(text, "javascript", "svc.js"),
            {"network", "logging", "auth", "filesystem"},
        )

    def test_require_call_is_an_import_only_in_the_js_family(self):
        # 他言語の `require(` は同じ綴りの普通の関数・メソッド呼び出し。
        # 言語で絞らないと import でない行が import として分類される
        # (マージ前レビューの指摘)。素の識別子としての `require(` を含めて
        # いるのは、メンバ呼び出しの除外だけでは塞げない形 (言語で絞らないと
        # 通ってしまう形) を固定するため。
        text = "cfg = require(requests)\nschema.require(redis)\nx = 1\n"
        self.assertEqual(self._cats(text, "python", "schema.py"), set())

    def test_member_require_call_is_not_a_commonjs_import(self):
        # `loader.require('redis')` は CommonJS の require ではない
        # (マージ前レビューの指摘)。
        text = "loader.require('redis');\nconst x = 1;\n"
        self.assertEqual(self._cats(text, "javascript", "svc.js"), set())
        # 素の識別子としての require は従来どおり import 行 (床テスト)。
        self.assertEqual(
            self._cats("import fs = require('fs');\n", "typescript", "svc.ts"),
            {"filesystem"},
        )

    def test_go_import_block_continuation_lines(self):
        text = (
            "package main\n"
            "\n"
            "import (\n"
            '\t"net/http"\n'
            '\t"database/sql"\n'
            '\t"log"\n'
            ")\n"
            "\n"
            "func main() {}\n"
        )
        self.assertEqual(self._cats(text, "go", "main.go"), {"network", "db"})

    def test_python_parenthesized_import_block(self):
        text = "from mypkg import (\n    requests,\n    logging,\n)\n"
        self.assertEqual(
            self._cats(text, "python", "foo.py"), {"network", "logging"}
        )

    def test_csharp_using(self):
        text = "using System.Net.Http;\nusing Serilog.Core;\n"
        self.assertIn("network", self._cats(text, "csharp", "Svc.cs"))

    def test_csharp_using_statement_is_not_an_import(self):
        # `using (var conn = ...)` はリソース解放ブロックの using **文** で
        # import ではない (マージ前レビューの指摘)。宣言側だけを拾う。
        lines = [
            "using (var conn = new SqlConnection(cs))",
            "using (Stream s = File.OpenRead(p))",
            "using System.Net.Http;",
        ]
        self.assertEqual(
            list(metrics._iter_import_lines(lines, "csharp")),
            ["using System.Net.Http;"],
        )

    def test_cpp_using_alias_is_not_an_import(self):
        # C++ の型エイリアス `using Client = http::Client;` は import ではない
        # (マージ前レビューの指摘)。`using` の import 判定は C# に限る。
        lines = [
            "using Client = http::Client;",
            "using Store = sql::Store;",
            "using namespace std;",
            "#include <vector>",
        ]
        self.assertEqual(
            list(metrics._iter_import_lines(lines, "cpp")), ["#include <vector>"]
        )
        self.assertEqual(
            self._cats("\n".join(lines) + "\n", "cpp", "svc.cpp"), set()
        )

    def test_using_declaration_is_not_an_import(self):
        # C# 8 の `using var conn = ...` と TypeScript 5.2 の
        # `using resource = ...` は**宣言**であって import ではない
        # (マージ前レビューの指摘)。括弧付きの using 文と違い `(` が直後に
        # 来ないため、旧版はどちらも import 行として分類していた。
        lines = [
            "using var conn = Redis.Connect(cs);",
            "using resource = auth.acquire();",
            "using System.Net.Http;",
            "using static System.Math;",
            "using HttpAlias = System.Net.Http;",
        ]
        # import 形 (名前空間 / static / エイリアス) は引き続き import 行。
        self.assertEqual(
            list(metrics._iter_import_lines(lines, "csharp")), lines[2:]
        )
        # 宣言側の行から db / auth のカテゴリが立たない。
        self.assertEqual(
            self._cats("\n".join(lines) + "\n", "csharp", "Svc.cs"), {"network"}
        )
        # TypeScript のリソース宣言も同じ (言語をまたいで同じ綴りが使われる)。
        self.assertEqual(
            self._cats("using session = auth.open();\n", "typescript", "a.ts"),
            set(),
        )

    def test_import_block_closed_by_paren_on_a_content_line(self):
        # 閉じ括弧が独立行ではなく内容行の末尾にある形 (`    beta)`)。旧版は
        # ここでブロックが閉じず、後続の最大 100 行を import 行として分類して
        # いた (マージ前レビューの指摘)。
        lines = [
            "from mypkg import (",
            "    alpha,",
            "    beta)",
            "",
            "engine = sqlalchemy.create_engine(DSN)",
            "session = redis.Redis()",
        ]
        self.assertEqual(
            list(metrics._iter_import_lines(lines, "python")),
            ["from mypkg import (", "    alpha,", "    beta)"],
        )
        # ブロックが閉じていれば、後続の `redis.Redis()` (import ではない)
        # から db カテゴリが立つこともない。
        text = "\n".join(lines) + "\n"
        self.assertEqual(self._cats(text, "python", "foo.py"), set())

    def test_import_block_closed_by_paren_with_a_trailing_comment(self):
        # 閉じ括弧の後に行末コメントがある形 (`    beta)  # コメント`)。旧版は
        # `endswith(")")` を満たさずブロックが閉じないまま、後続の最大 100 行を
        # import 行として分類していた (マージ前レビューの指摘)。
        lines = [
            "from mypkg import (",
            "    alpha,",
            "    beta)  # noqa: F401",
            "",
            "session = redis.Redis()",
        ]
        self.assertEqual(
            self._cats("\n".join(lines) + "\n", "python", "foo.py"), set()
        )
        # 行コメント記号は言語ごとに違う (Go は `//`)。
        go_lines = [
            "import (",
            '\t"log")  // 1 パッケージだけ残した',
            "",
            "var conn = redis.NewClient()",
        ]
        self.assertEqual(
            self._cats("\n".join(go_lines) + "\n", "go", "main.go"), set()
        )

    def test_import_block_opened_by_paren_with_a_trailing_comment(self):
        # 開き括弧の後に行末コメントがある形 (`from deps import (  # grouped`)。
        # 旧版は `endswith("(")` を満たさず継続行をまったく走査せず、ブロック
        # 形式の import からモジュール名が 1 件も分類されなかった
        # (マージ前レビューの指摘)。
        lines = [
            "from deps import (  # grouped by layer",
            "    requests,",
            "    redis,",
            ")",
            "x = 1",
        ]
        self.assertEqual(
            list(metrics._iter_import_lines(lines, "python")), lines[:3]
        )
        self.assertEqual(
            self._cats("\n".join(lines) + "\n", "python", "foo.py"),
            {"network", "db"},
        )
        # 行コメント記号は言語ごとに違う (Go は `//`)。
        go_lines = [
            "import (  // グループ分け",
            '\t"net/http"',
            '\t"database/sql"',
            ")",
            "func main() {}",
        ]
        self.assertEqual(
            self._cats("\n".join(go_lines) + "\n", "go", "main.go"),
            {"network", "db"},
        )

    def test_ruby_require_forms(self):
        text = "require 'net/http'\nrequire 'redis'\nrequire_relative 'auth/session'\n"
        self.assertEqual(
            self._cats(text, "ruby", "svc.rb"), {"network", "db", "auth"}
        )

    def test_powershell_import_module_is_recognized(self):
        # 大文字始まりが正規の綴りである唯一の import 形。IGNORECASE を外した
        # 分をここで明示的に補っている (カテゴリ辞書に載る語かどうかとは別)。
        lines = ["Import-Module Az.Accounts", "Import-Module Pester"]
        self.assertEqual(list(metrics._iter_import_lines(lines, "powershell")), lines)

    def test_uppercase_prose_is_not_an_import_line(self):
        lines = ["Use the following helper", "Import the module first", "IF YOU NEED IT"]
        self.assertEqual(list(metrics._iter_import_lines(lines, "python")), [])

    def test_modern_python_http_clients(self):
        # 1 語 1 ケース。まとめて書くと 1 語でも network に載っていれば通って
        # しまい、残りの語が辞書から落ちても検出できない。
        for module in ("httpx", "aiohttp", "websockets", "urllib3", "boto3"):
            with self.subTest(module=module):
                text = f"import {module}\n"
                self.assertIn("network", self._cats(text, "python", "svc.py"))

    def test_node_fs_specifiers(self):
        for specifier in ("node:fs", "fs/promises"):
            with self.subTest(specifier=specifier):
                text = f"import fs from '{specifier}';\n"
                self.assertIn(
                    "filesystem", self._cats(text, "typescript", "svc.ts")
                )

    def test_prose_lines_not_treated_as_imports(self):
        # 旧版は IGNORECASE だったため、docstring の英文が import 行として
        # 数えられていた。
        text = (
            '"""Module docs.\n'
            "\n"
            "Use the following helper when you need it.\n"
            "Import the module before calling it.\n"
            '"""\n'
            "x = 1\n"
        )
        self.assertEqual(self._cats(text, "python", "foo.py"), set())

    def test_unterminated_import_block_is_bounded(self):
        # 閉じ括弧を見失っても、ファイル全体を import 行として扱わない。
        # 打ち切り幅より後ろにある `requests` は import 行として拾われない。
        # 行位置は定数から導出せず固定する (定数を緩める mutation を検出できる
        # ようにするため)。
        self.assertLess(metrics._IMPORT_BLOCK_MAX_LINES, 400)
        body = [f"\tline{i}" for i in range(500)]
        body[400] = "\trequests,"
        text = "import (\n" + "\n".join(body) + "\n"
        result = metrics.compute(_loaded(text), "go", Path("/repo/main.go"))
        self.assertEqual(result.import_categories, ())

    def test_import_block_within_bound_is_scanned(self):
        # 打ち切り幅の内側は継続行として拾う (床テスト。上の境界テストが
        # 「そもそも継続行を読んでいない」ことで通ってしまうのを防ぐ)。
        text = "import (\n\trequests,\n)\n"
        result = metrics.compute(_loaded(text), "go", Path("/repo/main.go"))
        self.assertEqual(result.import_categories, ("network",))

    def test_original_import_forms_still_recognized(self):
        # 旧版が import 行として拾えていた形を落としていないこと (床テスト)。
        # カテゴリ辞書に載る語かどうかとは独立に、行の認識だけを固定する。
        lines = [
            "import requests",
            "from django.contrib.auth import authenticate",
            "use std::fs;",
            "#include <stdio.h>",
            "require('fs')",
        ]
        self.assertEqual(list(metrics._iter_import_lines(lines, "javascript")), lines)


WRAPPED_ES_IMPORTS = (
    "import {\n  useState,\n  useEffect,\n} from 'react';\n"
    "import {\n  PrismaClient,\n  Prisma,\n} from '@prisma/client';\n"
    "import {\n  captureException,\n  withScope,\n} from '@sentry/node';\n"
    "import {\n  sign,\n  verify,\n} from 'jsonwebtoken-jwt';\n"
)


class TestWrappedEsImports(unittest.TestCase):
    """0.6.6: 波括弧を折り返した ES の named import の閉じ行を import 行にする。

    旧版は 1 行目の ``import {`` だけを import 行とし、モジュール名のある
    ``} from '…'`` を読まなかった。
    """

    def _cats(self, text: str, language: str = "typescript") -> list[str]:
        return [c for c, _ in metrics._collect_import_categories(text.splitlines(), language)]

    def test_module_on_the_closing_line_is_classified(self):
        self.assertEqual(self._cats(WRAPPED_ES_IMPORTS), ["db", "ui", "logging", "auth"])

    def test_wrapped_and_single_line_imports_agree(self):
        single = (
            "import { useState, useEffect } from 'react';\n"
            "import { PrismaClient, Prisma } from '@prisma/client';\n"
            "import { captureException, withScope } from '@sentry/node';\n"
            "import { sign, verify } from 'jsonwebtoken-jwt';\n"
        )
        self.assertEqual(self._cats(single), self._cats(WRAPPED_ES_IMPORTS))

    def test_opening_forms(self):
        cases = {
            "type import": "import type {\n  A,\n} from 'axios';\n",
            "default and named": "import Client, {\n  A,\n} from 'axios';\n",
            "comment after the brace": "import { // grouped\n  A,\n} from 'axios';\n",
            "comment after the closing line": "import {\n  A,\n} from 'axios'; // pinned\n",
            "double quotes": 'import {\n  A,\n} from "axios";\n',
            "brace inside a comment of a name line": "import {\n  A, // }\n} from 'axios';\n",
            "no spaces around from": "import {\n  A,\n}from'axios';\n",
        }
        for label, text in cases.items():
            with self.subTest(label):
                self.assertEqual(self._cats(text), ["network"])

    def test_js_family_languages(self):
        for language in ("javascript", "javascriptreact", "typescriptreact", "vue", "svelte"):
            with self.subTest(language):
                self.assertEqual(self._cats("import {\n  A,\n} from 'axios';\n", language), ["network"])

    def test_forms_that_are_not_counted(self):
        # 数えすぎを足さない (床テスト)。
        cases = {
            "names inside the block": ("import {\n  Session,\n  Logger,\n} from './local';\n", "typescript"),
            "re-export": ("export {\n  A,\n} from 'axios';\n", "typescript"),
            "re-export after a single-line import": (
                "import { a } from './a';\nexport {\n  A,\n} from 'axios';\n", "typescript"
            ),
            "brace inside the module string": ("import x from 'a{b';\n} from 'axios';\n", "typescript"),
            "closing line without from": ("import {\n  A,\n} // axios\n", "typescript"),
            "first closing brace ends the block": (
                "import {\n  A,\n} = x;\n} from 'axios';\n", "typescript"
            ),
            "kotlin": ("import {\n  A,\n} from 'axios'\n", "kotlin"),
            "scala selector": ("import akka.{\n  Session }\nobject A\n", "scala"),
        }
        for label, (text, language) in cases.items():
            with self.subTest(label):
                self.assertEqual(self._cats(text, language), [])

    def test_imports_after_an_unclosed_brace_are_still_read(self):
        # 閉じを見失った ``import {`` の後ろにある本物の import 行を落とさない
        # (旧版が拾っていた行。失ってよい挙動は無い)。
        text = "import {\n  a,\nimport axios from 'axios';\nimport redis from 'redis';\n"
        self.assertEqual(self._cats(text), ["network", "db"])

    def test_unclosed_brace_block_is_bounded(self):
        # 行位置は定数から導出せず固定する (定数を緩める mutation を検出するため)。
        self.assertLess(metrics._IMPORT_BLOCK_MAX_LINES, 400)
        body = [f"  name{i}," for i in range(500)]
        body[400] = "} from 'axios';"
        text = "import {\n" + "\n".join(body) + "\n"
        self.assertEqual(self._cats(text), [])

    def test_closing_line_within_the_bound_is_read(self):
        body = [f"  name{i}," for i in range(90)]
        text = "import {\n" + "\n".join(body) + "\n} from 'axios';\n"
        self.assertEqual(self._cats(text), ["network"])


class TestMaskCommentsAndStrings(unittest.TestCase):
    def test_python_line_comment_and_string(self):
        masked = metrics.mask_comments_and_strings(
            "x = 'for example'  # if you need this\n", "python"
        )
        self.assertNotIn("for", masked)
        self.assertNotIn("if", masked)
        self.assertIn("x =", masked)

    def test_python_triple_quoted_block(self):
        text = '"""\nif for while\n"""\nx = 1\n'
        masked = metrics.mask_comments_and_strings(text, "python")
        self.assertNotIn("while", masked)
        self.assertIn("x = 1", masked)

    def test_c_family_block_comment(self):
        text = "/*\n * if for while\n */\nconst a = 1;\n"
        masked = metrics.mask_comments_and_strings(text, "javascript")
        self.assertNotIn("while", masked)
        self.assertIn("const a = 1;", masked)

    def test_js_template_literal_spans_lines(self):
        # テンプレートリテラルは改行を跨ぐ。行内で閉じる前提のパターンだと
        # マスクが最初の改行で止まり、本文の散文が制御フローとして残る
        # (マージ前レビューの指摘)。
        text = (
            "const doc = `\n"
            "if the value is missing, ask again\n"
            "for each row, switch to the next page\n"
            "`;\n"
            "export const a = 1;\n"
        )
        masked = metrics.mask_comments_and_strings(text, "javascript")
        self.assertNotIn("switch", masked)
        self.assertNotIn("for each", masked)
        self.assertIn("export const a = 1;", masked)
        # 行数は保つ (`_control_flow_density` の安全弁を無駄撃ちさせない)。
        self.assertEqual(len(masked.splitlines()), len(text.splitlines()))

    def test_escaped_backtick_does_not_close_a_template_literal(self):
        # ``\` `` はテンプレートリテラルの中のエスケープされたバッククォート。
        # 閉じ区切りと誤認すると、本当の閉じ記号が「新しい未終端文字列の開始」
        # になり、以降のコードが**全部**マスクされる (マージ前レビューの指摘)。
        text = (
            "const s = `use \\` here`;\n"
            "if (rows.length) {\n"
            "  for (const row of rows) switch (row.kind) {}\n"
            "}\n"
        )
        masked = metrics.mask_comments_and_strings(text, "javascript")
        self.assertNotIn("here", masked)  # 文字列本体は潰れている
        self.assertIn("if (rows.length)", masked)  # 閉じた後の実コードは残る
        self.assertIn("switch", masked)
        self.assertEqual(len(masked.splitlines()), len(text.splitlines()))

    def test_unterminated_multiline_string_with_backslashes_is_linear(self):
        # エスケープ交替 (`\\.`) と通常文字の交替が同じ位置 (`\`) で開始できると、
        # 閉じ記号を持たない長い文字列で組み合わせが指数爆発し、`re.sub` が
        # 事実上停止する (minify 済み bundle で実測)。hook は毎回の Write/Edit
        # で走るため、この停止はそのまま編集のハングになる。
        #
        # 別プロセスに時間予算を与えて固定する — 線形なら 1 ミリ秒未満、指数なら
        # 返らないので、タイムアウトが「壊れた」を意味する。
        script = (
            "import sys; sys.path.insert(0, %r)\n"
            "import metrics\n"
            "text = 'const r = `' + 'a\\\\b' * 400\n"
            "metrics.mask_comments_and_strings(text, 'javascript')\n"
            "print('ok')\n" % str(Path(metrics.__file__).parent)
        )
        proc = subprocess.run(
            [sys.executable, "-c", script],
            capture_output=True,
            text=True,
            timeout=30,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(proc.stdout.strip(), "ok")

    def test_url_inside_string_is_not_a_comment(self):
        masked = metrics.mask_comments_and_strings(
            'const u = "http://x"; if (u) {}\n', "javascript"
        )
        self.assertIn("if (u)", masked)

    def test_line_count_is_preserved(self):
        text = '"""\na\nb\n"""\nx = 1\n'
        masked = metrics.mask_comments_and_strings(text, "python")
        self.assertEqual(len(masked.splitlines()), len(text.splitlines()))

    def test_c_slash_line_comment_is_masked(self):
        # C は `#` を行コメントにしない代わりに `//` を持つ。片方だけ設定して
        # 他方を落とすと、C のコメント中の英単語が制御フローとして残る。
        masked = metrics.mask_comments_and_strings("// if\nint a;\n", "c")
        self.assertNotIn("if", masked)
        self.assertIn("int a;", masked)

    def test_hash_is_not_a_comment_in_c(self):
        # C 系で `#` を行コメント扱いすると `#if` / `#include` が消える。
        masked = metrics.mask_comments_and_strings("#if defined(X)\n", "c")
        self.assertIn("#if", masked)

    def test_rust_lifetime_is_not_a_string(self):
        # rust で `'` を文字列開始として扱うと、閉じ引用符を持たない
        # ライフタイム注釈 (`&'static`) が行末までを飲み込んで制御フローが消える。
        masked = metrics.mask_comments_and_strings(
            'let x: &\'static str = "y"; if x.is_empty() {}\n', "rust"
        )
        self.assertIn("if", masked)
        self.assertNotIn('"y"', masked)


class TestControlFlowDensity(unittest.TestCase):
    def test_known_ratio(self):
        text = "\n".join(
            [
                "if x:",
                "    pass",
                "for y in z:",
                "    pass",
                "a = 1",
                "b = 2",
            ]
        )
        # 6 non-empty lines, 2 with control-flow keywords (if/for)
        result = metrics.compute(_loaded(text), "python", Path("/repo/foo.py"))
        self.assertAlmostEqual(result.control_flow_density, 2 / 6)

    def test_blank_lines_excluded_from_denominator(self):
        text = "if x:\n\n\n    pass\n"
        result = metrics.compute(_loaded(text), "python", Path("/repo/foo.py"))
        # non-empty lines: "if x:" と "    pass" の 2 行、うち 1 行が control-flow
        self.assertAlmostEqual(result.control_flow_density, 1 / 2)


class TestControlFlowLanguageKeywords(unittest.TestCase):
    """0.4.0: 言語固有の分岐・繰り返し・例外構文を数える (旧版はいずれも 0)。"""

    def _density(self, text: str, language: str, name: str) -> float:
        return metrics.compute(
            _loaded(text), language, Path(f"/repo/{name}")
        ).control_flow_density

    # (元のテスト名, 入力, 言語, ファイル名, 期待する密度)。由来のコメントは行ごとに残す。
    _KEYWORD_CASES = (
        (
            "test_python_elif_try_match",
            "if a:\n    pass\nelif b:\n    pass\ntry:\n    pass\nmatch c:\n    pass\n",
            "python",
            "foo.py",
            # 8 行中 4 行 (if / elif / try / match)
            4 / 8,
        ),
        (
            # `match` は soft keyword。行内一致にすると re.match を使うだけの
            # ファイルが高密度に見える。
            "test_python_re_match_call_is_not_control_flow",
            "import re\nm = re.match(P, s)\nn = p.match(s)\n",
            "python",
            "foo.py",
            0.0,
        ),
        (
            # 文頭でも `match = ...` (代入) / `match(...)` (呼び出し) /
            # `match.group(0)` / `match[0]` は soft keyword を変数名として使って
            # いるだけで制御フローではない (マージ前レビューの指摘)。
            "test_python_match_as_a_variable_name_is_not_control_flow",
            "match = re.match(P, s)\nmatch(x)\nmatch.group(0)\nmatch[0]\n",
            "python",
            "foo.py",
            0.0,
        ),
        (
            # unless / until / rescue / elsif の 4 行
            "test_ruby_keywords",
            "x = 1 unless y\nuntil done\nend\nbegin\nrescue => e\nend\nelsif z\n",
            "ruby",
            "foo.rb",
            4 / 7,
        ),
        (
            # `case` だけ数えて `when` を落とすと、Ruby の case 式の分岐本数が
            # 密度に現れない (マージ前レビューの指摘)。
            "test_ruby_case_when",
            "case x\nwhen 1\nwhen 2\nend\n",
            "ruby",
            "foo.rb",
            3 / 4,
        ),
        (
            "test_rust_match_and_loop",
            "let v = match x {\n};\nloop {\n}\n",
            "rust",
            "foo.rs",
            2 / 4,
        ),
        (
            "test_kotlin_when",
            "val r = when (x) {\n}\n",
            "kotlin",
            "Foo.kt",
            1 / 2,
        ),
        (
            "test_go_select",
            "select {\ncase <-ch:\n}\n",
            "go",
            "foo.go",
            2 / 3,
        ),
        (
            # JavaScript の `str.match(...)` / `select` を制御フローとして
            # 数えないこと (言語別集合にしている理由)。
            "test_language_keywords_do_not_leak_across_languages",
            "const m = s.match(re);\nconst q = select(state);\nconst w = when(x);\n",
            "javascript",
            "foo.js",
            0.0,
        ),
        (
            # 未登録言語でも基本集合は従来どおり数える (床テスト)。
            "test_base_keywords_still_counted_for_unknown_language",
            "if (x) {\nfor (;;) {\nswitch (y) {\nz = 1\n",
            "generic",
            "foo.xyz",
            3 / 4,
        ),
    )

    def test_language_keywords_are_counted_as_control_flow(self):
        self.assertEqual(len(self._KEYWORD_CASES), 10)
        for label, text, language, name, expected in self._KEYWORD_CASES:
            with self.subTest(label):
                self.assertAlmostEqual(self._density(text, language, name), expected)

    def test_python_match_statement_with_parenthesized_subject(self):
        # `match (value):` (subject を括弧で囲む) / `match (a, b):`
        # (tuple subject) は正当な match 文。`(` を無条件に弾くと分子から
        # 漏れる (マージ前レビューの指摘)。行末コメントはマスク後に空白に
        # なるため `:` 終端の判定に影響しない。
        for subject in (
            "match (value):",
            "match (a, b):",
            "match(value):",
            "match (value):  # 分岐",
        ):
            with self.subTest(subject=subject):
                text = subject + "\n    pass\n"
                self.assertAlmostEqual(self._density(text, "python", "foo.py"), 1 / 2)


class TestControlFlowExcludesCommentsAndStrings(unittest.TestCase):
    def _density(self, text: str, language: str, name: str) -> float:
        return metrics.compute(
            _loaded(text), language, Path(f"/repo/{name}")
        ).control_flow_density

    # (元のテスト名, 入力, 言語, ファイル名, 期待する密度)。由来のコメントは行ごとに残す。
    _EXCLUDE_CASES = (
        (
            "test_python_comment_keywords_not_counted",
            "# if you need this, for each item\nx = 1\n",
            "python",
            "foo.py",
            0.0,
        ),
        (
            "test_python_string_keywords_not_counted",
            "MSG = 'for example, if this then switch'\ny = 2\n",
            "python",
            "foo.py",
            0.0,
        ),
        (
            "test_python_docstring_prose_not_counted",
            '"""\nif you need this, while working, for each item\n"""\nx = 1\n',
            "python",
            "foo.py",
            0.0,
        ),
        (
            "test_js_block_comment_not_counted",
            "/*\n * if for while switch\n */\nconst a = 1;\n",
            "javascript",
            "foo.js",
            0.0,
        ),
        (
            # Go の raw string (バッククォート) も改行を跨ぐ (マージ前レビューの指摘)。
            "test_go_raw_string_spans_lines",
            "const q = `\nif the row is missing\nfor each column\n`\nx := 1\n",
            "go",
            "foo.go",
            0.0,
        ),
        (
            # エスケープされたバッククォートを閉じ区切りと誤認すると、以降の行が
            # まるごと文字列扱いになり制御フローが 0 になる (マージ前レビューの
            # 指摘)。密度で固定する。
            "test_code_after_an_escaped_backtick_is_still_counted",
            "const s = `use \\` here`;\nif (a) {\n  for (const x of a) {}\n}\n",
            "javascript",
            "foo.js",
            0.5,
        ),
        (
            # 分子だけをマスクし、分母は元テキストの非空行のまま。
            "test_comment_lines_stay_in_denominator",
            "# if you need this\nif x:\n    pass\n",
            "python",
            "foo.py",
            1 / 3,
        ),
        (
            "test_code_after_inline_comment_marker_in_string_is_kept",
            'URL = "http://x/#frag"\nif URL:\n    pass\n',
            "python",
            "foo.py",
            1 / 3,
        ),
        (
            # C 系で `#` を行コメント扱いすると `#if` が消える。
            "test_c_preprocessor_conditional_still_counted",
            "#if defined(X)\nint a;\n#endif\n",
            "c",
            "foo.c",
            1 / 3,
        ),
    )

    def test_comments_and_strings_are_excluded_from_the_numerator(self):
        self.assertEqual(len(self._EXCLUDE_CASES), 9)
        for label, text, language, name, expected in self._EXCLUDE_CASES:
            with self.subTest(label):
                self.assertAlmostEqual(self._density(text, language, name), expected)

    def test_without_text_falls_back_to_per_line_masking(self):
        # 全文を渡さない呼び出しでは行単位のマスクになる。行コメントは消えるが、
        # 複数行文字列は行をまたぐため消えない (既知の限界)。
        lines = ["# if you need this", "if x:", "    pass"]
        self.assertAlmostEqual(
            metrics._control_flow_density(lines, "python", ""), 1 / 3
        )
        docstring_lines = ['"""', "if you need this", '"""', "x = 1"]
        self.assertAlmostEqual(
            metrics._control_flow_density(docstring_lines, "python", ""), 1 / 4
        )
        # 全文を渡せば複数行文字列も潰れる。
        self.assertAlmostEqual(
            metrics._control_flow_density(
                docstring_lines, "python", "\n".join(docstring_lines) + "\n"
            ),
            0.0,
        )

    def test_masking_is_skipped_when_the_line_count_shifts(self):
        # マスクは改行以外を同じ長さの空白に置き換えるため、`\x0c` (改ページ)
        # のように `splitlines()` が行区切りとして扱う文字が文字列リテラルの
        # 中にあると、マスク後だけ行数が減る。この安全弁 (行数がずれたら
        # マスクせず元の行で数える) を固定する。
        text = 'MSG = "if you need\x0c for each"\nif x:\n    pass\n'
        lines = text.splitlines()
        self.assertEqual(len(lines), 4)
        self.assertEqual(
            len(metrics.mask_comments_and_strings(text, "python").splitlines()), 3
        )
        # マスクが効いていれば `if x:` の 1 行だけ (1/4)。安全弁が働いて
        # 元の行で数えるため、文字列の中の if / for も数えられて 3/4 になる。
        self.assertAlmostEqual(
            metrics._control_flow_density(lines, "python", text), 3 / 4
        )


class TestTripleQuoteLanguages(unittest.TestCase):
    """0.6.0: 三重引用符の複数行文字列を言語別テーブルで持つ。

    0.5.0 までの対象は python / elixir だけで、Kotlin / C# (raw string) /
    Swift / Julia / Groovy の三重引用符はマスクが最初の改行で止まり、文字列の
    中の行頭 if / for が制御フロー密度に数えられていた。大きな SQL / doc 文字列
    を持つファイルで宣言的緩和が外れ、誤った分割助言が出る。
    """

    # (言語, ファイル名, 文字列を開く行, 文字列を閉じる行, 後続のコード行)
    _CASES = (
        ("kotlin", "OrderSchema.kt", 'val query = """', '"""', "val limit = 10"),
        ("csharp", "OrderSchema.cs", 'var query = """', '""";', "var limit = 10;"),
        ("swift", "OrderSchema.swift", 'let query = """', '"""', "let limit = 10"),
        ("julia", "order_schema.jl", 'query = """', '"""', "limit = 10"),
        ("groovy", "OrderSchema.groovy", 'def query = """', '"""', "def limit = 10"),
    )

    def _density(self, lines: list[str], language: str, name: str) -> float:
        text = "\n".join(lines) + "\n"
        return metrics.compute(
            _loaded(text), language, Path(f"/repo/{name}")
        ).control_flow_density

    def test_prose_inside_a_triple_quoted_block_is_not_control_flow(self):
        for language, name, opening, closing, trailing in self._CASES:
            with self.subTest(language=language):
                lines = [
                    opening,
                    "if the order is missing, the row is skipped",
                    "for each row, the total is recomputed",
                    closing,
                    trailing,
                ]
                self.assertAlmostEqual(self._density(lines, language, name), 0.0)

    def test_code_after_the_closing_delimiter_is_still_counted(self):
        # 床テスト: マスクが閉じ記号を見失うと以降のコードが丸ごと文字列扱いに
        # なり、制御フローが消える (「消しすぎ」方向の誤り)。閉じ記号の後の
        # ``if`` が残ることを固定する。
        for language, name, opening, closing, _ in self._CASES:
            with self.subTest(language=language):
                lines = [
                    opening,
                    "if the order is missing",
                    closing,
                    "if (limit > 0) {",
                    "}",
                ]
                self.assertAlmostEqual(self._density(lines, language, name), 1 / 5)

    def test_python_and_elixir_triple_quotes_are_unchanged(self):
        # 床テスト: 0.5.0 から対象だった 2 言語は ``'''`` も含めて挙動不変。
        for language, name in (("python", "foo.py"), ("elixir", "foo.ex")):
            for delimiter in ('"""', "'''"):
                with self.subTest(language=language, delimiter=delimiter):
                    lines = [delimiter, "if you need this, for each item", delimiter, "x = 1"]
                    self.assertAlmostEqual(self._density(lines, language, name), 0.0)

    def test_unregistered_language_keeps_the_old_behaviour(self):
        # Java も三重引用符 (text block) を持つが今回は登録していない。実測で
        # 必要になった言語だけを足す方針 (投機的に広げない) を挙動で固定する。
        lines = ['var query = """', "if the order is missing", '""";', "var limit = 10;"]
        self.assertAlmostEqual(self._density(lines, "java", "OrderSchema.java"), 1 / 4)


class TestImportBlockCommentOnlyLines(unittest.TestCase):
    """0.6.0: 括弧 import ブロック内の「コメントだけの行」は import 行ではない。

    ``// http clients`` のような見出しコメントを import 行として扱うと、その
    散文に含まれる語 (``http``) からカテゴリが立ち ``import_category_count``
    を水増しする。
    """

    def _cats(self, text: str, language: str, name: str) -> set[str]:
        return set(
            metrics.compute(_loaded(text), language, Path(f"/repo/{name}")).import_categories
        )

    def test_go_import_block_comment_line_does_not_raise_a_category(self):
        lines = [
            "package main",
            "",
            "import (",
            "\t// http clients are grouped here",
            '\t"database/sql"',
            ")",
            "",
            "func main() {}",
        ]
        self.assertEqual(
            list(metrics._iter_import_lines(lines, "go")),
            ["import (", '\t"database/sql"'],
        )
        self.assertEqual(self._cats("\n".join(lines) + "\n", "go", "main.go"), {"db"})

    def test_python_import_block_comment_line_does_not_raise_a_category(self):
        lines = [
            "from mypkg import (",
            "    # http clients are grouped here",
            "    alpha,",
            ")",
            "x = 1",
        ]
        self.assertEqual(
            list(metrics._iter_import_lines(lines, "python")),
            ["from mypkg import (", "    alpha,"],
        )
        self.assertEqual(self._cats("\n".join(lines) + "\n", "python", "foo.py"), set())

    def test_a_trailing_comment_does_not_drop_the_module_on_that_line(self):
        # 床テスト: 落とすのは**コメントだけの行**であって、行末コメント付きの
        # import 行は従来どおり残る。
        lines = ["import (", '\t"net/http" // client', ")"]
        self.assertEqual(
            list(metrics._iter_import_lines(lines, "go")),
            ["import (", '\t"net/http" // client'],
        )
        self.assertEqual(self._cats("\n".join(lines) + "\n", "go", "main.go"), {"network"})

    def test_blank_continuation_lines_are_still_skipped(self):
        # 床テスト: 空行を yield しない 0.5.0 の挙動は変わらない。
        lines = ["import (", "", '\t"net/http"', ")"]
        self.assertEqual(
            list(metrics._iter_import_lines(lines, "go")),
            ["import (", '\t"net/http"'],
        )


if __name__ == "__main__":
    unittest.main()
