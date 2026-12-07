"""walk (位置の情報と、入る入れ物の選択) と peel (wrapper を表で剥がす)。"""
from __future__ import annotations

import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
import shellread as sr  # noqa: E402
from shellread import Wrapper  # noqa: E402


def heads(cmd, into=sr.INTO_ALL, dialect=sr.BASH32):
    return [v.simple.words[0].value for v in sr.walk(sr.read(cmd, dialect), into) if v.simple.words]


class Walk(unittest.TestCase):
    def test_position_fields(self):
        vs = {v.simple.words[0].value: v for v in sr.walk(sr.read("a && b || c | d &\n! e; f"))}
        self.assertEqual([(vs[k].andor_op, vs[k].pipe_index, vs[k].pipe_len, vs[k].background, vs[k].negated)
                          for k in "abcdef"],
                         [(None, 0, 1, True, False), ("&&", 0, 1, True, False), ("||", 0, 2, True, False),
                          ("||", 1, 2, True, False), (None, 0, 1, False, True), (None, 0, 1, False, False)])

    def test_path_carries_the_enclosing_positions(self):
        vs = {v.simple.words[0].value: v.path for v in sr.walk(sr.read("a && ( b; c $(d) ) | e; ! { f; } &"))}
        self.assertEqual(vs["a"], ())
        self.assertEqual(vs["b"], ("&&", "|", "subshell"))
        self.assertEqual(vs["d"], ("&&", "|", "subshell", "cmdsub"))
        self.assertEqual(vs["e"], ())
        self.assertEqual(vs["f"], ("&", "!", "group"))

    def test_into_selects_the_containers(self):
        cmd = "a $(b) `c` <(d); ( e ); { f; }; if g; then h; fi; fn() { i; }; j <<E\n$(k)\nE"
        self.assertEqual(heads(cmd), list("bcdaefghikj"))
        self.assertEqual(heads(cmd, sr.INTO_ALL - {"cmdsub", "backtick", "procsub"}), list("aefghij"))
        self.assertEqual(heads(cmd, sr.INTO_ALL - {"function", "heredoc"}), list("bcdaefghj"))
        self.assertEqual(heads(cmd, ()), list("aj"))

    def test_substitutions_in_compound_words_and_redirect_targets(self):
        # 複合コマンドは、リダイレクトの先の置換 → 語の置換 → 本体の順に走る (両方のシェルで確かめた)
        self.assertEqual(heads("for x in $(a); do b; done >$(c)"), list("cab"))
        self.assertEqual(heads('{ a; } >"$(b)"; (c) 2>$(d)'), list("badc"))
        self.assertEqual(heads("case $(a) in $(b)) c;; esac"), list("abc"))
        self.assertEqual(heads("X=$(a) Y=($(b)) c >$(d)"), list("abdc"))

    def test_accepts_a_list_and_simples_returns_the_commands(self):
        r = sr.read("a; b")
        self.assertEqual([s.words[0].value for s in sr.simples(r.tree)], ["a", "b"])

    def test_odd_arguments_do_not_raise(self):
        r = sr.read("a $(b)")
        self.assertEqual(sr.walk(None), [])
        self.assertEqual(sr.walk("a; b"), [])
        self.assertEqual([v.simple.words[0].value for v in sr.walk(r, None)], ["b", "a"])
        self.assertEqual(sr.simples(r, 5), sr.simples(r))


SUDO = Wrapper(("sudo",), value_options=frozenset({"-u", "--user", "-D", "--chdir"}),
               stop_options=frozenset({"-l", "--list"}), cwd_options=frozenset({"-D", "--chdir"}))
ENV = Wrapper(("env",), value_options=frozenset({"-u", "-C", "--chdir"}), cwd_options=frozenset({"-C", "--chdir"}),
              assignments=True)
STRICT = Wrapper(("nice",), value_options=frozenset({"-n"}), flag_options=frozenset({"--quiet"}), unknown="stop")
TABLE = (SUDO, ENV, STRICT, Wrapper(("pnpm", "exec")), Wrapper(("watch",), shell_string="args"),
         Wrapper(("sh",), value_options=frozenset({"-c"}), shell_string="-c"))


def peel(cmd, table=TABLE, dialect=sr.BASH32):
    simple = sr.read(cmd, dialect).tree.items[0].first.commands[0]
    return sr.peel(simple, table, dialect)


def inner(p):
    return [w.value for w in p.inner.words]


class Peel(unittest.TestCase):
    def test_not_a_wrapper(self):
        p = peel("aws s3 ls")
        self.assertEqual((inner(p), p.layers, p.stopped), (["aws", "s3", "ls"], (), None))

    def test_value_options_in_every_form(self):
        for cmd in ("sudo -u root aws x", "sudo -uroot aws x", "sudo --user root aws x", "sudo --user=root aws x",
                    "sudo -Eu root aws x"):
            p = peel(cmd)
            self.assertEqual((inner(p), p.stopped), (["aws", "x"], None), cmd)
            self.assertIn(("root",), [(o.value,) for o in p.layers[0].options if o.name in ("-u", "--user")], cmd)

    def test_unknown_options_are_flags_by_default(self):
        p = peel("sudo -E -H --preserve-env=X aws x")
        self.assertEqual(inner(p), ["aws", "x"])
        self.assertEqual([(o.name, o.value) for o in p.layers[0].options],
                         [("-E", None), ("-H", None), ("--preserve-env", "X")])

    def test_double_dash_ends_options(self):
        self.assertEqual(inner(peel("sudo -- -u aws")), ["-u", "aws"])

    def test_nested_wrappers_and_env_assignments(self):
        p = peel("sudo -u root env A=1 B='x y' aws s3 ls")
        self.assertEqual(inner(p), ["aws", "s3", "ls"])
        self.assertEqual([layer.name for layer in p.layers], [("sudo",), ("env",)])
        self.assertEqual(p.layers[1].assignments, (("A", "1"), ("B", "x y")))

    def test_cwd_option(self):
        p = peel("sudo -D /tmp/x env -C sub aws x")
        self.assertEqual([(layer.cwd.name, layer.cwd.value) for layer in p.layers], [("-D", "/tmp/x"), ("-C", "sub")])
        p = peel("sudo -D $X aws x")
        self.assertEqual((p.layers[0].cwd.value, p.layers[0].cwd.dynamic, inner(p)), (None, True, ["aws", "x"]))

    def test_path_to_the_wrapper(self):
        self.assertEqual(inner(peel("/usr/bin/sudo aws x")), ["aws", "x"])

    def test_multi_word_wrapper(self):
        self.assertEqual(inner(peel("pnpm exec aws x")), ["aws", "x"])
        p = peel("pnpm install aws")
        self.assertEqual((inner(p), p.layers), (["pnpm", "install", "aws"], ()))

    def test_keeps_prefix_assignments_and_redirects(self):
        p = peel("X=1 sudo aws x >f")
        self.assertEqual(([a.name for a in p.inner.assignments], [r.op for r in p.inner.redirects]), (["X"], [">"]))

    def test_stop_reasons(self):
        self.assertEqual(peel("sudo -l aws").stopped, "stop-option")
        self.assertEqual(peel("nice --weird aws").stopped, "unknown-option")
        self.assertEqual(peel("nice -x aws").stopped, "unknown-option")
        self.assertEqual(inner(peel("nice --quiet -n 5 aws x")), ["aws", "x"])
        self.assertEqual(peel("sudo").stopped, "no-command")
        self.assertEqual(peel("sudo -u").stopped, "no-command")
        self.assertEqual(peel("$X aws").stopped, "dynamic")
        self.assertEqual(peel("sudo -$X aws").stopped, "dynamic")
        # 剥がすのをやめた層は、内側に残る
        p = peel("sudo sudo -l aws")
        self.assertEqual((p.stopped, len(p.layers), inner(p)), ("stop-option", 1, ["sudo", "-l", "aws"]))

    def test_dynamic_command_word_after_a_wrapper(self):
        p = peel("sudo $X y")
        self.assertEqual((len(p.layers), p.stopped, inner(p)), (1, "dynamic", [None, "y"]))

    def test_layer_limit(self):
        p = peel("sudo " * 40 + "aws")
        self.assertEqual(p.stopped, "limit")

    def test_shell_string_from_arguments(self):
        p = peel("watch 'aws s3 ls; kubectl get po' x")
        self.assertEqual(p.stopped, "shell-string")
        self.assertEqual([[w.value for w in s.words] for s in sr.simples(p.script)],
                         [["aws", "s3", "ls"], ["kubectl", "get", "po", "x"]])

    def test_shell_string_from_an_option(self):
        p = peel("sh -c 'aws x && gh y' arg0")
        self.assertEqual(p.stopped, "shell-string")
        self.assertEqual([s.words[0].value for s in sr.simples(p.script)], ["aws", "gh"])
        # その option が無ければ、wrapper として剥がさない
        p = peel("sh script.sh")
        self.assertEqual((p.stopped, p.layers, inner(p)), (None, (), ["sh", "script.sh"]))

    def test_shell_string_that_is_not_static(self):
        p = peel("sh -c \"$X\"")
        self.assertEqual((p.stopped, p.script), ("shell-string", None))
        p = peel("watch aws $X")
        self.assertEqual((p.stopped, p.script), ("shell-string", None))

    def test_shell_string_is_read_in_the_given_dialect(self):
        p = peel("watch 'a |& b'", dialect=sr.ZSH)
        self.assertEqual(p.script.dialect, sr.ZSH)
        self.assertEqual(p.script.unread, ())
        self.assertTrue(peel("watch 'a |& b'").script.unread)

    def test_empty_table_peels_nothing(self):
        p = peel("sudo aws", table=())
        self.assertEqual((inner(p), p.stopped), (["sudo", "aws"], None))


class PeelNeverRaises(unittest.TestCase):
    def test_odd_tables_and_arguments_return_an_unpeeled_result(self):
        s = sr.simples(sr.read("sudo -u x a"))[0]
        for table in (None, [None], [{"name": ("sudo",)}], 5,
                      [Wrapper(("sudo",), value_options=None)], [Wrapper(("sudo",), stop_options=None, cwd_options=None)]):
            got = sr.peel(s, table)
            self.assertIs(got.inner, s, table)
            self.assertEqual((got.layers, got.stopped), ((), "error"), table)
        self.assertEqual(sr.peel(None, []).stopped, "error")
        self.assertEqual(sr.peel(s, [Wrapper("sudo")]).layers, ())


if __name__ == "__main__":
    unittest.main()
