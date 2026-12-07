"""read / read_all の読み: 語・引用・comment・置換・heredoc・代入・リダイレクト・構造・印・方言差。

ここの期待値は、bash 3.2 と `zsh -f` で実際に走らせて確かめた形 (oracle/corpus.py の種) から書いている。
実シェルとの照合そのものは test_oracle.py が記録ファイルで行う。
"""
from __future__ import annotations

import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
import shellread as sr  # noqa: E402

BOTH = sr.DIALECTS


def words(cmd, dialect=sr.BASH32):
    """単純コマンドごとの語の値の列 (置換の中身が先)。決まらない語は None。"""
    return [[w.value for w in v.simple.words] for v in sr.walk(sr.read(cmd, dialect))]


def reasons(cmd, dialect=sr.BASH32):
    return sorted({m.reason for m in sr.read(cmd, dialect).marks})


def first(cmd, dialect=sr.BASH32):
    return sr.read(cmd, dialect).tree.items[0].first.commands[0]


class WordsAndSeparators(unittest.TestCase):
    def test_separators_split_commands(self):
        for d in BOTH:
            self.assertEqual(words('a x; b "y z" && c | d &\ne', d), [["a", "x"], ["b", "y z"], ["c"], ["d"], ["e"]])
            self.assertEqual(reasons('a x; b "y z" && c | d &\ne', d), [])

    def test_quotes_and_backslash_hide_separators(self):
        for d in BOTH:
            self.assertEqual(words("a 'b;c' \"d && e\" f\\;g h\\ i", d), [["a", "b;c", "d && e", "f;g", "h i"]])

    def test_adjacent_quoted_pieces_join_into_one_word(self):
        for d in BOTH:
            self.assertEqual(words("'a'\"b\"c\\d x", d), [["abcd", "x"]])

    def test_line_continuation_next_to_a_blank_is_skipped(self):
        for d in BOTH:
            cmd = "a \\\nb; c\\\n d; e \\\n\\\n f \\\n  --g"
            self.assertEqual(words(cmd, d), [["a", "b"], ["c", "d"], ["e", "f", "--g"]])
            self.assertEqual(reasons(cmd, d), [])
            self.assertEqual(words('a "x\\\ny" \'p\\\nq\'', d), [["a", "xy", "p\\\nq"]])
            # 予約語や代入の後ろの継続は、語をそこで終える
            self.assertEqual(words("if\\\n a; then\\\n b; fi; X=1\\\n c", d), [["a"], ["b"], ["c"]])
            # 区切りの記号の直後に語の文字が続く形は、何もつながらない
            self.assertEqual(words("a;\\\nb |\\\nc &&\\\nd >\\\nf; X=\\\n1 e; (\\\ng)", d),
                             [["a"], ["b"], ["c"], ["d"], ["e"], ["g"]])
            self.assertEqual(reasons("a;\\\nb |\\\nc &&\\\nd >\\\nf; X=\\\n1 e; (\\\ng)", d), [])

    def test_line_continuation_that_would_join_tokens_is_not_read(self):
        # シェルは継続を取り除いてから字句に切るので、前後がつながって予約語・代入・`&&`・`2>` などになる。
        # つながりうる形は読まずに止まる
        for cmd in ("c\\\nd", "i\\\nf a; then b; fi", "F\\\nOO=1 a", "X\\\n=1 a", "a &\\\n& b", "a |\\\n| b",
                    "a 2\\\n>f", "a >\\\n>f", "a <<E\\\nOF\nx\nEOF\n", "a <\\\n(b)", "(\\\n(a))", "a 'b'\\\nc",
                    "a <<\\\n-EOF\nEOF\nb\n-EOF\n"):
            for d in BOTH:
                self.assertIn(sr.UNPARSED, reasons(cmd, d), (cmd, d))

    def test_line_continuation_right_after_a_dollar_joins_the_expansion(self):
        for d in BOTH:
            self.assertEqual(words("a $\\\n(b) $\\\nX $\\\n{X} $\\\n\\\n((1+2))", d), [["b"], ["a", None, None, None, None]])
            self.assertEqual(words("a $\\\n'\\t'", d), [["a", "\t"]])
            self.assertEqual(words("a <<E\n$\\\n(b)\nE\n", d), [["b"], ["a"]])
            self.assertEqual(reasons("$\\\nX", d), [sr.DYNAMIC_COMMAND])
        self.assertEqual(words('a "$\\\n(b)"'), [["b"], ["a", None]])
        # zsh は二重引用符の中の `$` + 継続 + `(` を置換にしない (名前が続けば展開になる)
        self.assertEqual(words('a "$\\\n(b)" "$\\\nX"', sr.ZSH), [["a", None, None]])

    def test_double_quote_escapes(self):
        for d in BOTH:
            self.assertEqual(words('a "x\\"y" "x\\$y" "x\\\\y" "x\\cy"', d), [["a", 'x"y', "x$y", "x\\y", "x\\cy"]])

    def test_ansi_c_quote(self):
        for d in BOTH:
            self.assertEqual(words("a $'x\\'y;z' $'p\\nq'", d), [["a", "x'y;z", "p\nq"]])
            # 16 進や 8 進の表記はシェルごとに読みが違うので、値を決めない
            self.assertEqual(words("a $'\\x41'", d), [["a", None]])

    def test_ansi_c_is_literal_inside_double_quotes(self):
        for d in BOTH:
            self.assertEqual(words("a \"$'x'\"", d), [["a", "$'x'"]])

    def test_lone_dollar_is_literal(self):
        for d in BOTH:
            self.assertEqual(words('a $ x$ "$"', d), [["a", "$", "x$", "$"]])

    def test_bare_tells_reserved_words_from_quoted_ones(self):
        r = sr.read("'if' x")
        self.assertIsInstance(r.tree.items[0].first.commands[0], sr.Simple)
        self.assertEqual(words("'if' x"), [["if", "x"]])
        self.assertEqual(words("a if then fi"), [["a", "if", "then", "fi"]])

    def test_span_of_a_plain_word_slices_the_source(self):
        cmd = "aa  bb 'c c'"
        for w in first(cmd).words:
            self.assertIn(cmd[w.span.start:w.span.end], ("aa", "bb", "'c c'"))


class Comments(unittest.TestCase):
    def test_hash_at_word_start_is_a_comment(self):
        for d in BOTH:
            self.assertEqual(words("a # c; b\nd", d), [["a"], ["d"]])
            self.assertEqual(words("a;#c\nb", d), [["a"], ["b"]])

    def test_hash_inside_a_word_is_literal(self):
        for d in BOTH:
            self.assertEqual(words("a a#b '#' e\\ #f", d), [["a", "a#b", "#", "e #f"]])

    def test_comment_spans_are_reported(self):
        cmd = "a # c; b\nd"
        r = sr.read(cmd)
        self.assertEqual([cmd[c.start:c.end] for c in r.comments], ["# c; b"])

    def test_bash_keeps_reading_the_word_after_an_array_assignment(self):
        # bash は `a=(1 2)#` の `#` を comment にしない (後ろの `;` で区切られる)
        self.assertEqual(words("a=(1 2)#; b", sr.BASH32), [[], ["b"]])
        self.assertEqual(words("a=(1 2)#; b", sr.ZSH), [[]])


class Substitutions(unittest.TestCase):
    def test_command_substitution_is_read_and_comes_first(self):
        for d in BOTH:
            self.assertEqual(words('a $(b; c) "$(d | e)"', d), [["b"], ["c"], ["d"], ["e"], ["a", None, None]])

    def test_backticks(self):
        for d in BOTH:
            self.assertEqual(words("a `b|c` x", d), [["b"], ["c"], ["a", None, "x"]])
            # 外れないバックスラッシュ (`\a`) があっても、そのまま読める
            self.assertEqual(words("a `q\\b x`", d), [["qb", "x"], ["a", None]])

    def test_backticks_with_escapes_that_change_the_text_are_not_read(self):
        for d in BOTH:
            r = sr.read("a `b \\`c\\``", d)
            self.assertEqual(words("a `b \\`c\\``", d), [["a", None]])
            self.assertIn(sr.UNREAD_BODY, {m.reason for m in r.marks})

    def test_quotes_inside_substitution_do_not_end_the_outer_quote(self):
        for d in BOTH:
            self.assertEqual(words('a "$(b ")")" x', d), [["b", ")"], ["a", None, "x"]])

    def test_parameter_expansion_with_nested_substitution(self):
        for d in BOTH:
            self.assertEqual(words("a ${x:-$(b)} ${y:-`c`} \"${z:-$(d)}\"", d), [["b"], ["c"], ["d"], ["a", None, None, None]])

    def test_arithmetic_is_not_a_command_substitution(self):
        for d in BOTH:
            self.assertEqual(words("a $((1<<2)) $[1+2]", d), [["a", None, None]])
            self.assertEqual(words("a $((1 + $(b)))", d), [["b"], ["a", None]])

    def test_double_paren_that_does_not_close_as_arithmetic_is_a_subshell(self):
        for d in BOTH:
            self.assertEqual(words("a $((b); c)", d), [["b"], ["c"], ["a", None]])
            self.assertEqual(words("((b) ); c", d), [["b"], ["c"]])

    def test_process_substitution_even_in_the_middle_of_a_word(self):
        for d in BOTH:
            self.assertEqual(words("a x<(b) >(c)", d), [["b"], ["c"], ["a", None, None]])

    def test_dynamic_parts_make_the_value_unknown(self):
        for d in BOTH:
            self.assertEqual(words("a $X \"$X\" x${X}y * ? [ab] {p,q} ~ x{1..3}", d),
                             [["a", None, None, None, None, None, None, None, None, None]])
            # 展開にならない括弧と波括弧は literal
            self.assertEqual(words("a [ {x} {} x~y", d), [["a", "[", "{x}", "{}", "x~y"]])

    def test_single_quotes_inside_a_quoted_default_value_do_not_quote(self):
        # 二重引用符の中の `${x:-'…'}` では `'` は文字で、中の置換は実行される (bash 3.2 は既定値の演算子だけ)
        for d in BOTH:
            for op in (":-", "-", ":=", "=", ":+", "+", ":?", "?"):
                self.assertEqual(words('a "${X%s\'$(b)\'}"' % op, d), [["b"], ["a", None]], op)
            self.assertEqual(words("a ${X:-'$(b)'}", d), [["a", None]])
        # bash 3.2 で引用になるのは、前後を削る演算子の pattern の中だけ (変数に値がある形で確かめた)
        for op in ("#", "##", "%", "%%"):
            self.assertEqual(words('a "${X%s\'$(b)\'}"' % op), [["a", None]], op)
        # 置き換えは、置き換える文字列の側で引用にならない。全体を引用にならないものとして読む
        for op in ("/", "//", "/x/", "//x/"):
            self.assertEqual(words('a "${X%s\'$(b)\'}"' % op), [["b"], ["a", None]], op)
        self.assertEqual(words('a "${X:-\'}\'}" c'), [["a", None, "c"]])
        self.assertEqual(words('a "${X[1]:-\'$(b)\'}" "${!X-\'$(c)\'}" "${X[1]#\'$(d)\'}"'), [["b"], ["c"], ["a", None, None, None]])
        # 演算子を見分けられない形は、引用にならないものとして読む (bash 3.2 は b を実行する)
        self.assertEqual(words('a "${X[a]b]:-\'$(b)\'}" c'), [["b"], ["a", None, "c"]])

    def test_bash32_pairs_single_quotes_when_it_looks_for_the_closing_brace(self):
        # bash 3.2 は二重引用符の中でも `}` を探すときに `'` を対にする。対の中が静的なのは前後を削る演算子のときだけ
        self.assertEqual(words('a "${X:-\'}"\'$(b)\'"\'}" c'), [["b"], ["a", None, "c"]])
        self.assertEqual(words('a "${X/x/\'}"\'$(b)\'"\'}" c'), [["b"], ["a", None, "c"]])
        self.assertEqual(words('a "${X:-\'}" \'$(b)\' "\'}" c'), [["b"], ["a", None, "c"]])
        self.assertEqual(words('a "${X:-\'}${Y#\'}$(b)\'}" c')[0], ["b"])
        self.assertEqual(words("a <<E\n${X:-'}${Y#'}$(b)'}\nE")[0], ["b"])
        self.assertEqual(words('[[ a == "${X:-\'}"\'$(b)\'"\'}" ]] && a')[0], ["b"])
        self.assertEqual(words('case a in "${X:-\'}"\'$(b)\'"\'}") a;; esac')[0], ["b"])
        self.assertIn(sr.UNCLOSED_QUOTE, reasons('a "${X:-\'}" c'))   # bash は構文エラー
        # zsh は対にしない
        self.assertEqual(words('a "${X:-\'}" \'$(b)\' "\'}" c', sr.ZSH), [["a", None, "$(b)", "'}", "c"]])
        # zsh の二重引用符の中で、添字に引用符がある形は閉じの探し方が変わる。読まない
        self.assertIn(sr.UNPARSED, reasons('a "${X[\'}"\'$(b)\'"\']}" c', sr.ZSH))
        self.assertEqual(words('a "${X[\'}"\'$(b)\'"\']}" c')[0], ["b"])
        self.assertEqual(reasons('a "${X[1]:-b}" "${X[$i]}" c', sr.ZSH), [sr.DYNAMIC_WORD])

    def test_zsh_subscripts_inside_a_parameter_expansion(self):
        # 二重引用符の中: 添字の括弧の中の引用符と、括弧が開いたままの `}` は、閉じの位置が決まらない。読まない
        for cmd in ('a "${(@)X[\'}"\'$(b)\'"\']}" c', 'a "${X[1][\'}"\'$(b)\'"\']}" c',
                    'a "${${X}[\'}"\'$(b)\'"\']}" c', 'a "${X[${Y:-\'}"\'$(b)\'"\'}]}" c',
                    'a "${X[}"\'$(b)\'"]}" c', "a ${X[}'$(b)']} c", "a <<E\n${X[}'$(b)']}\nE"):
            self.assertIn(sr.UNPARSED, reasons(cmd, sr.ZSH), cmd)
        # 引用の外: 添字の括弧の中の `'…'` の置換は実行される (外側の ${…} の添字の中でも)
        for cmd in ("a ${${X}['$(b)']} c", "a ${(@)X['$(b)']} c", "a ${X[1]['$(b)']} c", "a ${X[${Y:-'$(b)'}]} c"):
            self.assertEqual(words(cmd, sr.ZSH), [["b"], ["a", None, "c"]], cmd)
        # 普通の添字は読める
        self.assertEqual(reasons('a "${X[1]}" "${X[1,2]}" "${X[$i]:-b}" ${X[(r)a*]} c', sr.ZSH), [sr.DYNAMIC_WORD])
        self.assertEqual(words('a "${X[$(b)]}" c', sr.ZSH), [["b"], ["a", None, "c"]])
        # bash 3.2 は括弧を数えない
        self.assertEqual(words('a "${X:-a[b}" c'), [["a", None, "c"]])
        self.assertEqual(reasons('a "${X:-a[b}" c'), [sr.DYNAMIC_WORD])

    def test_quotes_do_not_quote_where_the_shell_reads_arithmetic(self):
        # 部分文字列の offset と length は算術として読まれ、`'…'` の中の置換も実行される (引用の外でも)
        for d in BOTH:
            for body in ("x:1:'$(b)'", "x:'$(b)'", "x: -'$(b)'", "x[@]:1:'$(b)'", "@:1:'$(b)'", "x:-${y:1:'$(b)'}"):
                self.assertEqual(words("a ${%s} c" % body, d), [["b"], ["a", None, "c"]], body)
            # 既定値の演算子と pattern の中では、引用の外の `'` は引用になる
            for body in ("x:-'$(b)'", "x-'$(b)'", "x#'$(b)'", "x%%'$(b)'", "x/'$(b)'"):
                self.assertEqual(words("a ${%s} c" % body, d), [["a", None, "c"]], body)
        # zsh の添字と param flag の中も同じ
        for word in ("${x['$(b)']}", "${#x[1+'$(b)']}", "${x[(i)'$(b)']}", "${(l:'$(b)':)x}", "$x[$(b)]", "$x[1,`b`]",
                     "\"$x[$(b)]\""):
            self.assertEqual(words("a %s c" % word, sr.ZSH), [["b"], ["a", None, "c"]], word)
        self.assertEqual(words("a $x[1] c $x[", sr.ZSH), [["a", None, "c", None]])

    def test_zsh_bare_subscript_stops_at_anything_that_could_end_the_word(self):
        # zsh は語の区切りで `$x[` の語を終える。`]` まで添字として読まない (パイプ・背景の相手が走る)
        self.assertIn(sr.UNPARSED, reasons('a $x[1 | b ]', sr.ZSH))
        self.assertIn(sr.UNPARSED, reasons('a $x[1 & b ]', sr.ZSH))
        self.assertEqual(words('a $x[1] | b ]', sr.ZSH), [["a", None], ["b", "]"]])
        # 添字の中の引用符とエスケープも、閉じの位置が決まらない (`a $x['a]' | b '] x'` は b を起動する)
        for cmd in ("a $x['a]' | b '] x'", 'a $x["a]" ; b "] x"', 'a "$x[1" | b "]"', "a $x['$(b)'] c",
                    "a $x[1,'$(b)']", 'a "$x[\'$(b)\']"', "a $x[a\\] | b ]"):
            self.assertIn(sr.UNPARSED, reasons(cmd, sr.ZSH), cmd)
        # 添字の中で `${`・`(`・バッククォートが閉じない形も、zsh の添字の範囲と合わない
        self.assertEqual(words("a ${z:-$x[${y:-]}] c}", sr.ZSH), [["a", None]])
        self.assertIn(sr.UNPARSED, reasons("a ${z:-$x[${y:-]}] c}", sr.ZSH))
        self.assertEqual(words("a $(f $x[(r)(a]$(b))] c)", sr.ZSH), [["f", None], ["a", None]])
        self.assertIn(sr.UNPARSED, reasons("a $x[`b]` c` d", sr.ZSH))
        # 範囲の中で閉じている形は読める
        self.assertEqual(words("a $x[${y:-1}] $x[(r)(ab)] $x[$((1+2))] $x[`b`] c", sr.ZSH), [["b"], ["a", None, None, None, None, "c"]])
        # bash 3.2 は `$x` の後ろの `[` を文字として読む
        self.assertEqual(words('a $x[1 | b ]'), [["a", None], ["b", "]"]])

    def test_zsh_dollar_flags_before_a_name_are_expansions(self):
        self.assertEqual(words("a $=X $~X $^X $+X b$=X", sr.ZSH), [["a", None, None, None, None, None]])
        self.assertEqual(words("a $=X $~X $^X $+X"), [["a", "$=X", "$~X", "$^X", "$+X"]])
        self.assertEqual(reasons("X=b; $=X", sr.ZSH), [sr.DYNAMIC_COMMAND])

    def test_bracket_expression_with_quoted_or_escaped_characters(self):
        for d in BOTH:
            self.assertEqual(words("a [f' 'x] [f\\ x] [f\";\"x] [$X]f] [ f ] b[", d),
                             [["a", None, None, None, None, "[", "f", "]", "b["]])

    def test_zsh_counts_braces_inside_parameter_expansion(self):
        # zsh は `${x:-{} #}` を 1 つの展開として読み、bash は最初の `}` で閉じて残りを comment にする
        cmd = "a ${x:-{} #}; b"
        self.assertEqual(words(cmd, sr.BASH32), [["a", None]])
        self.assertEqual(words(cmd, sr.ZSH), [["a", None], ["b"]])


class Heredocs(unittest.TestCase):
    def test_body_is_not_code(self):
        cmd = "a <<EOF && b\nx; y\nEOF\nc"
        for d in BOTH:
            self.assertEqual(words(cmd, d), [["a"], ["b"], ["c"]])
            h = first(cmd, d).redirects[0].heredoc
            self.assertEqual((h.delimiter, h.quoted, h.closed, cmd[h.body.start:h.body.end]), ("EOF", False, True, "x; y\n"))

    def test_unquoted_body_runs_its_substitutions(self):
        cmd = "a <<EOF\n$(b) `c` $X\nEOF"
        for d in BOTH:
            r = sr.read(cmd, d)
            self.assertEqual(words(cmd, d), [["b"], ["c"], ["a"]])
            self.assertEqual([v.path for v in sr.walk(r)][:2], [("heredoc", "cmdsub"), ("heredoc", "backtick")])

    def test_quoted_delimiter_keeps_the_body_literal(self):
        for cmd in ("a <<'EOF'\n$(b)\nEOF", "a <<\\EOF\n$(b)\nEOF", "a <<\"E\"OF\n$(b)\nEOF"):
            for d in BOTH:
                self.assertEqual(words(cmd, d), [["a"]], cmd)
                self.assertTrue(first(cmd, d).redirects[0].heredoc.quoted)

    def test_dash_strips_tabs_before_the_delimiter(self):
        cmd = "a <<-EOF\n\tx\n\tEOF\nb"
        for d in BOTH:
            self.assertEqual(words(cmd, d), [["a"], ["b"]])

    def test_unquoted_heredoc_ends_at_the_delimiter_after_joining_continued_lines(self):
        for d in BOTH:
            self.assertEqual(words("a <<EOF\nEO\\\nF\nb\nEOF\n", d), [["a"], ["b"], ["EOF"]])
            self.assertEqual(words("a <<EOF\nx\\\nEOF\nb\nEOF\nc", d), [["a"], ["c"]])
            self.assertEqual(words("a <<EOF\nx\\\\\nEOF\nb", d), [["a"], ["b"]])
            self.assertEqual(words("a <<EOF\nE\\\nO\\\nF\nb", d), [["a"], ["b"]])
            # タブを落とすのは、つないだ行の先頭だけ
            self.assertEqual(words("a <<-EOF\n\tEO\\\nF\nb\nEOF\n", d), [["a"], ["b"], ["EOF"]])
            self.assertEqual(words("a <<-EOF\n\tEO\\\n\tF\nb\nEOF\n", d), [["a"]])
            # 引用された区切り語の heredoc は、行をつながない
            self.assertEqual(words("a <<'EOF'\nEO\\\nF\nEOF\nb", d), [["a"], ["b"]])

    def test_two_heredocs_on_one_line(self):
        cmd = "a <<A; b <<B\nx\nA\ny\nB\nc"
        for d in BOTH:
            self.assertEqual(words(cmd, d), [["a"], ["b"], ["c"]])

    def test_unclosed_heredoc_is_marked_and_swallows_the_rest(self):
        cmd = "a <<EOF\nx\nb"
        for d in BOTH:
            self.assertEqual(words(cmd, d), [["a"]])
            self.assertEqual(reasons(cmd, d), [sr.UNCLOSED_HEREDOC])

    def test_heredoc_opened_inside_a_substitution_ends_with_it(self):
        # 置換の中に改行が無ければ、本文は置換の終わりで閉じる。後ろの行はコマンドとして読む
        cmd = "a $(b <<E) x\nc\nE"
        for d in BOTH:
            self.assertEqual(words(cmd, d), [["b"], ["a", None, "x"], ["c"], ["E"]])

    def test_bash32_closes_a_substitution_by_counting_parens(self):
        # bash 3.2 は `E)` の `)` で置換を閉じ、heredoc をそこで終える。zsh は構文エラーにする
        cmd = "a $(b <<E\nx\nE)"
        self.assertEqual(words(cmd, sr.BASH32), [["b"], ["a", None]])
        self.assertEqual(reasons(cmd, sr.BASH32), [sr.DYNAMIC_WORD])
        self.assertIn(sr.UNCLOSED_CONSTRUCT, reasons(cmd, sr.ZSH))

    def test_bash32_substitution_ends_early_at_a_paren_in_a_heredoc_body(self):
        # bash 3.2 は heredoc の本文の `)` でも置換を閉じる。zsh は本文として読む
        cmd = "a $(b <<E\nx) y\nE\n) z"
        self.assertIn(sr.UNPARSED, reasons(cmd, sr.BASH32))
        self.assertEqual(words(cmd, sr.ZSH), [["b"], ["a", None, "z"]])

    def test_bash32_case_pattern_paren_closes_a_substitution(self):
        cmd = "a $(case x in x) b;; esac)"
        self.assertTrue(set(reasons(cmd, sr.BASH32)) & {sr.UNPARSED, sr.UNCLOSED_CONSTRUCT})
        self.assertEqual(words(cmd, sr.ZSH), [["b"], ["a", None]])
        self.assertEqual(words("a $(case x in (x) b;; esac)", sr.BASH32), [["b"], ["a", None]])


class AssignmentsAndRedirects(unittest.TestCase):
    def test_assignment_forms(self):
        s = first("X=1 Y+=2 Z[0]=3 W= cmd arg")
        self.assertEqual([(a.name, a.op, a.indexed, a.value.value) for a in s.assignments],
                         [("X", "=", False, "1"), ("Y", "+=", False, "2"), ("Z", "=", True, "3"), ("W", "=", False, "")])
        self.assertEqual([w.value for w in s.words], ["cmd", "arg"])

    def test_assignment_only_and_after_command_word(self):
        self.assertEqual(first("X=1").words, ())
        s = first("cmd X=1")
        self.assertEqual((s.assignments, [w.value for w in s.words]), ((), ["cmd", "X=1"]))

    def test_bash32_subscript_before_the_command_word_takes_blanks_and_operators(self):
        # bash 3.2 は、コマンド語より前の `名前[` から対応する `]` までを、空白や記号を含めて 1 語として読む
        for cmd in ("X[a b]=1 c", "X['a b']=1 c", 'X["a b"]=1 c', "X[a;b]=1 c", "X[a|b]+=1 c", "X[a\nb]=1 c",
                    "X[a[b]d]=1 c", "Y=1 X[a&&b]=1 Z[e f]=2 c", "X[a b]=(1 2) c"):
            self.assertEqual(words(cmd), [["c"]], cmd)
            self.assertEqual(sr.read(cmd).unread, (), cmd)
        s = first("X[a b]+=1 c")
        self.assertEqual([(a.name, a.op, a.indexed) for a in s.assignments], [("X", "+=", True)])
        self.assertEqual(words("X[$(a) b]=$(d) c"), [["a"], ["d"], ["c"]])
        # 代入にならない形は、1 つのコマンド語 (値は決めない)
        self.assertEqual(words("X[a b] c; X[a b]x c; X[a b d\ne ] c"), [[None, "c"], [None, "c"], [None, "c"]])
        self.assertIn(sr.UNCLOSED_CONSTRUCT, reasons("X[a b c"))
        # 引用符を見る数え方と見ない数え方で対応がずれる形は読まない
        for cmd in ("X['a]'b]=1 c", 'X[a"]"b]=1 c', "X[a\\]b]=1 c"):
            self.assertIn(sr.UNPARSED, reasons(cmd), cmd)
        # 引数の位置では、bash も記号で分ける。zsh はこの読み方をしない
        self.assertEqual(words("c X[a;b]=1"), [["c", "X[a"], ["b]=1"]])
        self.assertIn(sr.UNPARSED, reasons("X[a;b]=1 c", sr.ZSH))

    def test_zsh_subscript_with_quotes_or_expansions_before_the_command_word_is_not_read(self):
        # zsh は添字を算術として読み、`'…'` の中の置換も実行する (`x['$(cmd)']=1`)。この形は読まずに止まる
        for cmd in ("x['$(b)']=1 a", "a[$V]=1 b", 'a["k"]=1 b', "a[1+'$(b)']=1 c"):
            self.assertIn(sr.UNPARSED, reasons(cmd, sr.ZSH), cmd)
        self.assertEqual(words("a[1]=x b; a[k]+=y c", sr.ZSH), [["b"], ["c"]])
        self.assertEqual(words("x['$(b)']=1 a"), [["b"], ["a"]])

    def test_array_assignment_has_no_value_and_is_marked(self):
        for d in BOTH:
            s = first("X=(a $(b) c) cmd", d)
            self.assertIsNone(s.assignments[0].value)
            self.assertEqual([w.value for w in s.assignments[0].elements], ["a", None, "c"])
            self.assertEqual(words("X=(a $(b) c) cmd", d), [["b"], ["cmd"]])
            self.assertIn(sr.DYNAMIC_WORD, reasons("X=(a b) cmd", d))

    def test_declaration_takes_an_array_argument(self):
        for d in BOTH:
            self.assertEqual(words("declare -a X=(a b); c", d), [["declare", "-a", None], ["c"]])

    def test_dynamic_assignment_value(self):
        s = first("X=$(b) Y=~ Z=a:~/b cmd")
        self.assertEqual([a.value.value for a in s.assignments], [None, None, None])

    def test_tilde_after_equals_in_an_argument(self):
        # bash は引数でも `名前=~` を展開する。zsh が展開するのは宣言の引数だけ
        self.assertEqual(words("a x=~", sr.BASH32), [["a", None]])
        self.assertEqual(words("a x=~", sr.ZSH), [["a", "x=~"]])
        self.assertEqual(words("export x=~", sr.ZSH), [["export", None]])
        self.assertEqual(words("a x+=~ y+=b:~/k"), [["a", None, None]])
        self.assertEqual(words("a x+=~", sr.ZSH), [["a", "x+=~"]])

    def test_redirect_forms(self):
        s = first("a >f 2>&1 <in >>out &>all >|c <>rw 3>&-")
        self.assertEqual([(r.fd, r.op, r.target.value) for r in s.redirects],
                         [(None, ">", "f"), ("2", ">&", "1"), (None, "<", "in"), (None, ">>", "out"), (None, "&>", "all"),
                          (None, ">|", "c"), (None, "<>", "rw"), ("3", ">&", "-")])
        self.assertEqual([w.value for w in s.words], ["a"])

    def test_redirect_before_and_between_words(self):
        for d in BOTH:
            self.assertEqual(words("> f a x", d), [["a", "x"]])
            self.assertEqual(words("a > f x y", d), [["a", "x", "y"]])

    def test_bash32_dash_after_dup_operator_is_a_token_of_its_own(self):
        # bash は `>&`・`<&` の後ろの `-` を 1 字の字句にし (fd を閉じる)、続きを次の語として読む
        for cmd, want in (("a s3 ls >&---profile=prod", ["a", "s3", "ls", "--profile=prod"]), ("a 2>&-x y", ["a", "x", "y"]),
                          ("a >& -x y", ["a", "x", "y"]), ("a 3<&-q y", ["a", "q", "y"]), ("a >&-- y", ["a", "-", "y"]),
                          ("a >&-'x' y", ["a", "x", "y"]), ("a >&\\\n-x y", ["a", "x", "y"]), ("a >&- -x", ["a", "-x"]),
                          ("a >&2-x y", ["a", "y"]), ("a >&-", ["a"])):
            self.assertEqual(words(cmd), [want], cmd)
        self.assertEqual(first("a 2>&-x").redirects[0].target.value, "-")
        # zsh は `-x` をリダイレクト先として読む
        self.assertEqual(words("a >&-x y", sr.ZSH), [["a", "y"]])
        self.assertEqual(first("a >&-x y", sr.ZSH).redirects[0].target.value, "-x")

    def test_zsh_fd_forms(self):
        self.assertEqual(words("a {fd}  >f x; b {fd} x", sr.ZSH), [["a", "x"], ["b", "{fd}", "x"]])
        self.assertEqual(words("a {fd}  >f x"), [["a", "{fd}", "x"]])
        # `{名前}` とリダイレクトの間は、行の継続も許す
        self.assertEqual(words('a {x} \\\n>f b', sr.ZSH), [["a", "b"]])
        self.assertEqual(words('a {x}\\\n>f b; c {x} \\\n\\\n<f d', sr.ZSH), [["a", "b"], ["c", "d"]])
        self.assertEqual(words('a {x} \\\n2>f b', sr.ZSH), [["a", "{x}", "b"]])
        self.assertEqual(words("a 2&>f x; b 12&>f x; c 2 &>f x; d 2&>>f x", sr.ZSH),
                         [["a", "x"], ["b", "12", "x"], ["c", "2", "x"], ["d", "x"]])
        self.assertEqual(words("a 2&>f x"), [["a", "2", "x"]])
        self.assertEqual(words("a >>& f x; b >>&| f y; c >>&!f z", sr.ZSH), [["a", "x"], ["b", "y"], ["c", "z"]])
        self.assertIn(sr.UNPARSED, reasons("a >>& f x"))

    def test_here_string(self):
        s = first("a <<<'x;y' b")
        self.assertEqual([(r.op, r.target.value) for r in s.redirects], [("<<<", "x;y")])
        self.assertEqual([w.value for w in s.words], ["a", "b"])

    def test_multi_digit_fd_is_bash_only(self):
        self.assertEqual(words("a 12>f", sr.BASH32), [["a"]])
        self.assertEqual(words("a 12>f", sr.ZSH), [["a", "12"]])

    def test_zsh_fd_variable(self):
        self.assertEqual(words("a {fd}>f", sr.BASH32), [["a", "{fd}"]])
        self.assertEqual(words("a {fd}>f", sr.ZSH), [["a"]])
        self.assertEqual(first("a {fd}>f", sr.ZSH).redirects[0].fd, "{fd}")

    def test_append_both_is_zsh_only(self):
        self.assertIn(sr.UNPARSED, reasons("a &>> f", sr.BASH32))
        self.assertEqual(words("a &>> f b", sr.ZSH), [["a", "b"]])


class Structure(unittest.TestCase):
    def test_compound_kinds_and_paths(self):
        cases = {
            "(a; b)": ("subshell",),
            "{ a; b; }": ("group",),
            "if a; then b; fi": ("if",),
            "while a; do b; done": ("while",),
            "until a; do b; done": ("until",),
            "for i in 1 2; do a; b; done": ("for",),
        }
        for cmd, path in cases.items():
            for d in BOTH:
                r = sr.read(cmd, d)
                self.assertEqual(r.tree.items[0].first.commands[0].kind, path[0], cmd)
                self.assertEqual([v.path for v in sr.walk(r)], [path, path], cmd)
                self.assertEqual(reasons(cmd, d), [], cmd)

    def test_if_elif_else_bodies_in_order(self):
        for d in BOTH:
            self.assertEqual(words("if a; then b; elif c; then d; else e; fi; f", d), [["a"], ["b"], ["c"], ["d"], ["e"], ["f"]])

    def test_case_clauses(self):
        for d in BOTH:
            self.assertEqual(words("case $(s) in x) a;; y|z) b; c;; (w) d;; esac; e", d), [["s"], ["a"], ["b"], ["c"], ["d"], ["e"]])
            self.assertEqual(words("case x in esac; e", d), [["e"]])

    def test_case_fallthrough_is_zsh_only(self):
        self.assertIn(sr.UNPARSED, reasons("case x in x) a ;& y) b ;; esac", sr.BASH32))
        self.assertEqual(words("case x in x) a ;& y) b ;; esac", sr.ZSH), [["a"], ["b"]])

    def test_for_forms(self):
        for d in BOTH:
            self.assertEqual(words("for x; do a; done", d), [["a"]])
            self.assertEqual(words("for x in a b; { c; }", d), [["c"]])
            self.assertEqual(words("for ((i=0;i<2;i++)); do a $i; done", d), [["a", None]])
            self.assertEqual(first("for x in a b; do c; done", d).name, "x")

    def test_function_definitions_are_read_and_marked(self):
        for cmd in ("f() { a x; }; f", "function f { a x; }; f", "function f() { a x; }; f", "f ()\n{ a x; }\nf"):
            for d in BOTH:
                self.assertEqual(words(cmd, d), [["a", "x"], ["f"]], cmd)
                self.assertEqual(reasons(cmd, d), [sr.ALIAS_OR_FUNCTION], cmd)
                self.assertEqual(sr.walk(sr.read(cmd, d))[0].path, ("function", "group"), cmd)

    def test_function_with_a_simple_command_body_is_zsh_only(self):
        self.assertIn(sr.UNPARSED, reasons("f() a x; f", sr.BASH32))
        self.assertEqual(words("f() a x; f", sr.ZSH), [["a", "x"], ["f"]])

    def test_alias_is_marked(self):
        for d in BOTH:
            self.assertEqual(reasons("alias x='a b'; x", d), [sr.ALIAS_OR_FUNCTION])

    def test_cond_and_arith_commands(self):
        for d in BOTH:
            self.assertEqual(words("[[ $(a) == x && -n y ]] || b", d), [["a"], ["b"]])
            self.assertEqual(words("[[ x =~ a(b|c) ]]; b", d), [["b"]])
            self.assertEqual(words("((1+2)) && a", d), [["a"]])
            self.assertEqual(first("[[ -n x ]]", d).kind, "cond")
            self.assertEqual(first("((1+2))", d).kind, "arith")
            self.assertEqual(words("[[ a < b || c > d ]] && e", d), [["e"]])
        # bash は `[[ ]]` の中でもプロセス置換を実行する。zsh は構文エラーにする
        self.assertEqual(words("[[ -n <(a) || -n >(b) ]] && c"), [["a"], ["b"], ["c"]])
        self.assertEqual(words("[[ -n <(a) ]] && c", sr.ZSH), [["c"]])

    def test_redirects_after_a_compound(self):
        for d in BOTH:
            self.assertEqual(words("{ a; } >f 2>&1 | b", d), [["a"], ["b"]])
            self.assertEqual(first("if a; then b; fi >f", d).redirects[0].target.value, "f")

    def test_closing_reserved_word_right_after_a_compound(self):
        for d in BOTH:
            self.assertEqual(words("f() { if a; then b; fi }; c", d), [["a"], ["b"], ["c"]])
            self.assertEqual(words("{ (a) }; c", d), [["a"], ["c"]])

    def test_negation_and_time(self):
        for d in BOTH:
            p = sr.read("! a | b; time c", d).tree.items
            self.assertEqual((p[0].first.negated, p[1].first.timed), (True, True))
            self.assertEqual(words("! a | b; time c", d), [["a"], ["b"], ["c"]])
        self.assertEqual(words("time -p a", sr.BASH32), [["a"]])
        self.assertEqual(words("time -p a", sr.ZSH), [["-p", "a"]])
        # bash 3.2 は `!` の後ろやパイプラインの途中の `time` をコマンドとして読む
        self.assertEqual(words("! time a", sr.BASH32), [["time", "a"]])
        self.assertEqual(words("! time a", sr.ZSH), [["a"]])
        self.assertEqual(words("a | time b", sr.BASH32), [["a"], ["time", "b"]])
        self.assertEqual(words("a | time b", sr.ZSH), [["a"], ["b"]])
        # zsh が `time` を予約語として読むのは、1 つのパイプラインに 1 回だけ
        self.assertEqual(words("time a | time b", sr.ZSH), [["a"], ["time", "b"]])
        self.assertEqual(words("a | time b | time c", sr.ZSH), [["a"], ["b"], ["time", "c"]])
        self.assertEqual(words("time time a; b | time time c", sr.ZSH), [["time", "a"], ["b"], ["time", "c"]])
        self.assertEqual(words("time time a", sr.BASH32), [["time", "a"]])
        self.assertIn(sr.UNPARSED, reasons("a | time", sr.ZSH))

    def test_empty_commands_are_zsh_only(self):
        for cmd in ("a; ; b", ";a", "a & ; b"):
            self.assertIn(sr.UNPARSED, reasons(cmd, sr.BASH32), cmd)
            self.assertEqual(reasons(cmd, sr.ZSH), [], cmd)
        self.assertEqual(words("a; ; b", sr.ZSH), [["a"], ["b"]])

    def test_pipe_both_is_zsh_only(self):
        self.assertIn(sr.UNPARSED, reasons("a |& b", sr.BASH32))
        self.assertEqual(words("a |& b", sr.ZSH), [["a"], ["b"]])

    def test_group_closing_brace(self):
        # bash は `}` を、コマンドの位置にあるときだけ閉じとして読む。zsh はどこでも閉じる
        self.assertIn(sr.UNCLOSED_CONSTRUCT, reasons("{ a }", sr.BASH32))
        self.assertEqual(words("{ a }; b", sr.ZSH), [["a"], ["b"]])
        self.assertEqual(reasons("{ a }; b", sr.ZSH), [])
        self.assertEqual(words("a }", sr.BASH32), [["a", "}"]])
        self.assertIn(sr.UNPARSED, reasons("a }", sr.ZSH))

    def test_zsh_only_constructs_are_left_unparsed(self):
        for cmd in ("for x (a b) c", "repeat 2 a", "() { a; }", "foreach x (a b) c; end", "a (b)"):
            self.assertIn(sr.UNPARSED, reasons(cmd, sr.ZSH), cmd)


class Marks(unittest.TestCase):
    def test_dynamic_command_and_word(self):
        for d in BOTH:
            self.assertEqual(reasons("$X y", d), [sr.DYNAMIC_COMMAND])
            self.assertEqual(reasons("a $X", d), [sr.DYNAMIC_WORD])
            self.assertEqual(reasons("a >$X", d), [sr.DYNAMIC_WORD])

    def test_zsh_runs_a_command_for_a_bare_redirect(self):
        self.assertEqual(reasons("< f", sr.BASH32), [])
        self.assertEqual(reasons("< f", sr.ZSH), [sr.DYNAMIC_COMMAND])

    def test_unclosed_quotes(self):
        for cmd in ("a 'x", 'a "x', "a `x", "a $'x"):
            for d in BOTH:
                self.assertIn(sr.UNCLOSED_QUOTE, reasons(cmd, d), cmd)
                self.assertTrue(sr.read(cmd, d).unread, cmd)

    def test_unclosed_constructs(self):
        for cmd in ("(a", "{ a", "if a; then b", "a $(b", "case x in", "while a; do b"):
            for d in BOTH:
                self.assertIn(sr.UNCLOSED_CONSTRUCT, reasons(cmd, d), cmd)

    def test_syntax_errors_are_unparsed_to_the_end(self):
        cmd = "a; b ) c"
        for d in BOTH:
            r = sr.read(cmd, d)
            self.assertEqual([(m.reason, m.span.start, m.span.end) for m in r.marks], [(sr.UNPARSED, 5, len(cmd))])
            self.assertEqual(words(cmd, d), [["a"], ["b"]])
        # 読めなくなった位置を含む最上位のコマンドの先頭から、末尾までが印になる
        cmd = "a; { b; c | | d; }; e"
        for d in BOTH:
            r = sr.read(cmd, d)
            self.assertEqual([(m.reason, m.span.start, m.span.end) for m in r.marks], [(sr.UNPARSED, 3, len(cmd))])
        for cmd in ("a | | b", "a && && b", "a;; b", "&a", "{ a; } b", "if a; then b; fi c", "a | ! b", "! ! a"):
            for d in BOTH:
                self.assertTrue(sr.read(cmd, d).unread, cmd)

    def test_unread_lists_only_the_ranges_the_tree_does_not_cover(self):
        r = sr.read("a $X; f() { b; }")
        self.assertEqual(r.unread, ())
        self.assertTrue(r.marked(sr.DYNAMIC_WORD))
        self.assertTrue(sr.read("a 'x").unread)

    def test_too_large(self):
        cmd = "a " * (sr.MAX_LENGTH // 2 + 1)
        r = sr.read(cmd)
        self.assertEqual((r.tree.items, [m.reason for m in r.marks]), ((), [sr.TOO_LARGE]))

    def test_too_deep(self):
        for unit in ("$(", "(", "${x:-", "{ ", "if ", "`a \"", '"$('):
            for d in BOTH:
                r = sr.read(unit * (sr.MAX_DEPTH * 4), d)
                self.assertTrue(r.unread, (unit, d))
        for d in BOTH:
            self.assertEqual(reasons("( " * 200 + "a" + " )" * 200, d), [sr.TOO_DEEP])

    def test_nesting_just_under_the_limit_is_read(self):
        depth = sr.MAX_DEPTH - 1
        cmd = "( " * depth + "a" + " )" * depth
        for d in BOTH:
            self.assertEqual(words(cmd, d), [["a"]])
            self.assertEqual(reasons(cmd, d), [])


class Dialects(unittest.TestCase):
    def test_locale_string(self):
        self.assertEqual(words('a $"b"', sr.BASH32), [["a", "b"]])
        self.assertEqual(words('a $"b"', sr.ZSH), [["a", "$b"]])

    def test_equals_expansion(self):
        self.assertEqual(words("a =b = ==", sr.BASH32), [["a", "=b", "=", "=="]])
        self.assertEqual(words("a =b = ==", sr.ZSH), [["a", None, "=", "=="]])
        self.assertEqual(words("a =(b)", sr.ZSH), [["b"], ["a", None]])

    def test_trailing_backslash(self):
        self.assertEqual(words("a \\", sr.BASH32), [["a"]])
        self.assertEqual(words("a \\", sr.ZSH), [["a", ""]])

    def test_reserved_word_after_assignment(self):
        self.assertEqual(words("X=1 if; b", sr.BASH32), [["if"], ["b"]])
        self.assertIn(sr.UNPARSED, reasons("X=1 if; b", sr.ZSH))

    def test_read_all_merges_when_both_agree(self):
        got = sr.read_all("a x && b")
        self.assertEqual(len(got), 1)
        self.assertEqual(got[0].dialects, sr.DIALECTS)

    def test_read_all_returns_both_and_marks_the_split(self):
        cmd = "a; b |& c"
        got = sr.read_all(cmd)
        self.assertEqual([r.dialect for r in got], [sr.BASH32, sr.ZSH])
        for r in got:
            self.assertIn((sr.DIALECT_SPLIT, 3, len(cmd)), [(m.reason, m.span.start, m.span.end) for m in r.marks])
        self.assertTrue(all(r.unread for r in got))

    def test_read_all_split_when_only_values_differ(self):
        got = sr.read_all('a $"b"')
        self.assertEqual(len(got), 2)
        self.assertEqual({r.marks[0].reason for r in got}, {sr.DIALECT_SPLIT})

    def test_read_alone_never_marks_dialect_split(self):
        for d in BOTH:
            self.assertNotIn(sr.DIALECT_SPLIT, reasons("a |& b", d))


if __name__ == "__main__":
    unittest.main()
