"""cd が後ろの PR 操作の cwd を変えるかの 3 分類 (command._CdTracker)。

- 変えない: 元の cwd を検査する
- 変えるか確かでない: 止める
- 確かに変える: 合成して検査する

期待値は、PATH の先頭に偽の gh を置いた bash 3.2 / zsh -f / bash 5.2 で実際に走らせた $PWD。
ここの RealShellTest は、手元にあるシェルで同じことを確かめる。
"""
from __future__ import annotations

import importlib.util
import os
import shlex
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import _testutil

import command
from command import find_invocations, unresolved_reason

_GH = "gh pr create --fill"


def _load_entry():
    spec = importlib.util.spec_from_file_location("vpr_entry_cd", Path(__file__).resolve().parent.parent / "__main__.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod

# gh は元の cwd で走る。止めずに元の cwd を検査する
NO_EFFECT = (
    f"(cd a) && {_GH}",
    f"(cd a); {_GH}",
    f"(cd a)\n{_GH}",
    f"(cd a && true) && {_GH}",
    f"(cd a && git push) && {_GH}",
    f"(cd a && make)\n{_GH}",
    f"X=$(cd a); {_GH}",
    f"X=$(cd a) && {_GH}",
    f"ROOT=$(cd .. && pwd); {_GH}",
    f"ROOT=$(cd .. && pwd)\n{_GH}",
    f"(cd a) && X=1 {_GH}",
    f"(cd a) && ({_GH})",
    f"(cd a);({_GH})",
    f"X=$(cd a);({_GH})",
    f"X=$(cd a) && \n({_GH})",
    f"cd a | cat; {_GH}",
    f"cd a | cat && {_GH}",
    f"cd a | {_GH}",
    f"true | cd a | cat; {_GH}",
    f"cd a & {_GH}",
    f"cd a &\n{_GH}",
    f"true && cd a & {_GH}",
    f"env cd a; {_GH}",
    f"env -- cd a; {_GH}",
    f"env -i cd a; {_GH}",
    f"env A=1 cd a; {_GH}",
    f"nohup cd a; {_GH}",
    f"nohup -- cd a; {_GH}",
    f"for i in 1 2; do (cd a && true); done; {_GH}",
    f"if true; then (cd a); fi; {_GH}",
    f"{{ (cd a); }}; {_GH}",
    # `)` + 区切り + `(` は 1 つの token になり、後ろの `(` が前置きに現れない
    f"(true);(cd a); {_GH}",
    f"(true)\n(cd a)\n{_GH}",
    f"X=$(true)\n(cd a; true)\n{_GH}",
    # 引用された記号は括弧でも区切りでもない
    f"X=$(foo ')'; cd a); {_GH}",
    f"foo ';' cd a; {_GH}",
    f"foo '&&' cd a && {_GH}",
    f"foo ')';(cd a); {_GH}",
    f"(foo ')'; cd a); {_GH}",
    # 語の途中に見える引用: `'a '` と `)` と `;` と `' b'` で、括弧はここで閉じている
    f"(cd a; foo 'a ');' b'; {_GH}",
    f'(cd a; foo "a ");" b"; {_GH}',
    # コマンド語が展開でも、cd を書いていなければ読まない
    f"$c d; {_GH}",
    f"${{c}} d; {_GH}",
    f"$x; {_GH}",
    f"$G --summary; {_GH}",
    f"$PY cd.py; {_GH}",
    f"$V/foo --dir cd; {_GH}",
    f"X=`date +%s`; {_GH}",
    f"V=`cat VERSION`; {_GH}",
    f"NAME=`basename $PWD`; {_GH}",
    f"ROOT=`cd .. && pwd`; {_GH}",
    f"X=`cd a`; {_GH}",
)

# gh は確かな cd の先で走る (cd_steps)
SURE = (
    (f"cd a && {_GH}", ("a",)),
    (f"cd a; {_GH}", ("a",)),
    (f"cd a\n{_GH}", ("a",)),
    (f"cd a 2>/dev/null; {_GH}", ("a",)),
    (f"cd a >/dev/null && {_GH}", ("a",)),
    (f">/dev/null cd a; {_GH}", ("a",)),
    (f"builtin cd a; {_GH}", ("a",)),
    (f"A=1 cd a; {_GH}", ("a",)),
    (f"! cd a; {_GH}", ("a",)),
    (f"git push && cd a && {_GH}", ("a",)),
    (f"cd a && git push; {_GH}", ("a",)),
    (f"cd a && git add . && {_GH}", ("a",)),
    (f"cd a; git push; {_GH}", ("a",)),
    (f"cd a && cd b; {_GH}", ("a", "b")),
    (f"cd a && make && cd b && {_GH}", ("a", "b")),
    (f"if cd a; then {_GH}; fi", ("a",)),
    (f"if true; then cd a; {_GH}; fi", ("a",)),
    (f"{{ cd a; }} && {_GH}", ("a",)),
    (f"{{ cd a; }}; {_GH}", ("a",)),
    (f"cd a && {{ cd b; }} && {_GH}", ("a", "b")),
    (f"cd a || exit; {_GH}", ("a",)),
    (f"cd a || {{ echo no; exit 1; }}; {_GH}", ("a",)),
    (f"(cd a && {_GH})", ("a",)),
    (f"(cd a; {_GH})", ("a",)),
    (f"X=$(cd a; {_GH}) true", ("a",)),
    (f"cd a; ({_GH})", ("a",)),
    (f"cd a && ({_GH})", ("a",)),
    (f"cat <<'EOF'\nIt's\nEOF\ncd a; {_GH}", ("a",)),
    (f"git push && (cd a; {_GH})", ("a",)),
    (f"(true);(cd a; {_GH})", ("a",)),
    (f"make; cd a && cd b; {_GH}", ("a", "b")),
    (f"echo HOME; cd a; {_GH}", ("a",)),
    (f"echo $x; cd a; {_GH}", ("a",)),
    (f"cd a; \"$V\"/make; {_GH}", ("a",)),
    (f"cd a; $V/make; {_GH}", ("a",)),
    # 引用された記号は括弧でも区切りでもない
    (f"(cd a; foo ')'; {_GH})", ("a",)),
    (f"(cd a && git log --grep ')' && {_GH})", ("a",)),
    (f"foo '(' ; cd a; foo ')' ; {_GH}", ("a",)),
    (f"foo \\( ; cd a; foo \\) ; {_GH}", ("a",)),
    (f"find . \\( -name a \\) -exec foo {{}} \\; ; cd a && {_GH}", ("a",)),
    (f"find . -name a -exec foo {{}} \\; && cd a && {_GH}", ("a",)),
    (f"(cd a; foo ')'')'; {_GH})", ("a",)),
    (f"(cd a; foo \\)\\); {_GH})", ("a",)),
    (f"(cd a; foo >')'; {_GH})", ("a",)),
    (f"(cd a; foo ')'>/dev/null; {_GH})", ("a",)),
    (f"cd a; foo \")\" ''; {_GH}", ("a",)),
    # 引数の function / case は関数定義や case 文ではない
    (f"grep function foo.py; cd a && {_GH}", ("a",)),
    (f"grep case foo.py; (make); cd a && {_GH}", ("a",)),
    # 値の中のコマンドが無くても `&&` の後ろは同じリストで走る
    (f"X=$(make) && cd a && {_GH}", ("a",)),
    (f'X="$(make)" && cd a && {_GH}', ("a",)),
    (f'X="$(make)"; cd a; {_GH}', ("a",)),
    (f'X="$((1))" && cd a; {_GH}', ("a",)),
    (f"X=1 && cd a; {_GH}", ("a",)),
)

# シェルや実行時の値で cwd が変わる。止める
MAYBE = (
    # パイプの右は zsh だけ移る
    f"true | cd a; {_GH}",
    f"true | cd a && {_GH}",
    f"cat <<EOF | cd a; {_GH}\nb\nEOF",
    # `||` の両側
    f"cd a || cd b; {_GH}",
    f"cd a || cd /tmp; {_GH}",
    f"cd a || true; {_GH}",
    f"false || cd a; {_GH}",
    f"true || cd a; {_GH}",
    f"true || \ncd a; {_GH}",
    # `&&` の前に別のコマンドがあり、後ろが `;` で続く (前が失敗すると cd は走らず gh は走る)
    f"false && cd a; {_GH}",
    f"[ -d a ] && cd a; {_GH}",
    f"false &&\ncd a; {_GH}",
    f"false && \ncd a; {_GH}",
    f"false && # c\ncd a; {_GH}",
    f"false && cd a || {_GH}",
    f"cd a && make && cd b; {_GH}",
    f"(false) && cd a; {_GH}",
    f"false && cd a && true || {_GH}",
    f"({{ cd a; }} | cat; {_GH})",
    f"cd \"$WT\"; cd a | cat; {_GH}",
    f"cd b; chdir a; {_GH}",
    f"cd b; $x cd a; {_GH}",
    # コマンド語が展開で、cd を書いた形。出力がコマンドになる形も読めない
    f"$(echo cd a); {_GH}",
    f'$(echo "cd a"); {_GH}',
    f"`echo cd a`; {_GH}",
    f"`echo cd` d; {_GH}",
    f"`cd a`; {_GH}",
    f"$(echo chdir a); {_GH}",
    f"X=$(a) $y cd a; {_GH}",
    f"X=$(a) `y` cd a; {_GH}",
    # 括弧を挟んでもループの中はループの中
    f"for i in 1; do (true); cd a && {_GH}; done",
    f"(while true; do cd a && {_GH}; exit; done)",
    f"! cd b && cd a; {_GH}",
    # 引数の置換の中の区切りは cd の区切りではない (パイプの左や `&` の前と読まない)
    f"cd $(foo | cat); {_GH}",
    f"cd $(foo & foo); {_GH}",
    f"cd a <(foo & foo); {_GH}",
    f"cd a$(foo | cat); {_GH}",
    f"env cd $(foo | cat); {_GH}",
    # backtick と `${` は shlex が開きと閉じを分けないので、中の区切りで語が切れる
    f"cd `echo a | cat`; {_GH}",
    f"cd `echo a & wait`; {_GH}",
    f"cd a `foo | cat`; {_GH}",
    f"builtin cd `echo a | cat`; {_GH}",
    f"cd ${{X:-`echo a | cat`}}; {_GH}",
    f"cd ${{X:-a|b}}; {_GH}",
    # 二重引用符の中の置換の内側に記号があると、走査が読み違えて本物の記号を隠しうるので、cwd を変えうる語があれば止める
    # (止めすぎを含む。先頭の 5 件は実際には a で走るが、後ろの形と走査では区別できない)
    f'(cd a; X="$(foo ")")"; {_GH})',
    f'(cd a; foo "$(foo ")" bar)"; {_GH})',
    f'(cd a; foo "$(foo "a)b")"; {_GH})',
    f'(cd a; foo "`foo ")"`"; {_GH})',
    f'foo "$(foo "(")"; cd a; foo "$(foo ")")"; {_GH}',
    f'foo "$(foo ${{x%(*}})" && cd a && foo ")" && {_GH}',
    f'foo "$(foo # (\nfoo)" && cd a && foo ")" && {_GH}',
    f'foo "$(foo ${{x%(*}})" | cd a ; foo ")" ; {_GH}',
    f'foo "$(foo ${{x%(*}})" & cd a ; foo ")" ; {_GH}',
    f'X="$(foo ${{x%(*}})"\ncd a\nfoo ")"\n{_GH}',
    # 値の中のコマンドが失敗すると `&&` の後ろの cd は走らず、`;` の後ろの gh は走る
    f"X=$(make) && cd a; {_GH}",
    f'X="$(make)" && cd a; {_GH}',
    f"X=`make` && cd a; {_GH}",
    # zsh だけ移る
    f"builtin chdir a; {_GH}",
    f"$x chdir a; {_GH}",
    f"command -p chdir a; {_GH}",
    # 括弧が閉じないまま、括弧の中で gh を読む (zsh は `#\` で読みが割れて、元の cwd で走らせる)
    f"$(\"\"&cd a;(a) #\\\n(\ncd'');{_GH}",
    # 区切りとまとめて 1 token になった () (zsh の無名関数)
    f"true;() {{ cd a; }}; {_GH}",
    # 語の位置に置いた function / case
    f"true && function f {{ cd a; }}; f; {_GH}",
    f"time function f {{ cd a; }}; f; {_GH}",
    f"foo $(function f {{ cd a; }}; f; {_GH})",
    f"`function f {{ cd a; }}; f; {_GH}`",
    f"true; (case a in a) true;; esac; cd a); {_GH}",
    # `&` の前のリスト
    f"cd a && true & {_GH}",
    f"{{ cd a; }} & {_GH}",
    f"{{ cd a; }} && true & {_GH}",
    f"{{ cd a; }} & (true); {_GH}",
    # 分岐・ループ・波括弧のサブシェル
    f"if false; then cd a; fi; {_GH}",
    f"if true; then cd a; fi; {_GH}",
    f"if false; then cd a; else {_GH}; fi",
    f"if cd a; then true; fi; {_GH}",
    f"for i in 1; do cd a; done; {_GH}",
    f"while false; do cd a; done; {_GH}",
    f"case a in a) cd a;; esac; {_GH}",
    f"case a in b) cd a;; esac; {_GH}",
    f"case a in a) cd a; {_GH};; esac",
    f"case a in a) chdir a;; esac; {_GH}",
    f"case a in a)\ncd a;; esac; {_GH}",
    f"(case a in a) true;; esac; cd a); {_GH}",
    f"{{ cd a; }} | cat; {_GH}",
    f"false && {{ cd a; }}; {_GH}",
    f"false && {{ true; cd a; }}; {_GH}",
    # 関数の中の cd は呼ばれたときに走る
    f"f() {{ cd a; }}; f; {_GH}",
    f"f() {{\ncd a\n}}\nf\n{_GH}",
    f"f ( ) {{ cd a; }}; f; {_GH}",
    f"function f {{ cd a; }}; f; {_GH}",
    f"f() {{ chdir a; }}; f; {_GH}",
    # 語の並びでは読まないが移る、シェルで割れる
    f"X=$(a b) cd a; {_GH}",
    f"X=$(cd b) cd a; {_GH}",
    f"$x cd a; {_GH}",
    f"${{x}} cd a; {_GH}",
    f"$(true) cd a; {_GH}",
    f"`true` cd a; {_GH}",
    f"command cd a; {_GH}",
    f"command -- cd a; {_GH}",
    f"command -p cd a; {_GH}",
    f"builtin -- cd a; {_GH}",
    f"time cd a; {_GH}",
    f"time -p cd a; {_GH}",
    f"exec cd a; {_GH}",
    f"chdir a; {_GH}",
    f"cd a b; {_GH}",
    # 行き先が変わる
    f"CDPATH=/tmp cd a; {_GH}",
    f"CDPATH=/tmp; cd a; {_GH}",
    f"export CDPATH=/tmp; cd a; {_GH}",
    f"cdpath=/tmp; cd a; {_GH}",
    f"HOME=/tmp cd; {_GH}",
    f"HOME=/tmp cd ~/x; {_GH}",
    # 引数なしの cd は $HOME に移る
    f"cd; {_GH}",
    f"cd a && cd && {_GH}",
    # 変えない cd に続く相対の cd は起点を読まない (従来どおり)
    f"(cd a); cd b; {_GH}",
    f"cd a | cat; cd b; {_GH}",
    f"env cd a; cd b; {_GH}",
    f"nohup -- cd a; cd b; {_GH}",
)


def _reading(cmd: str):
    found = find_invocations(cmd)
    reason = unresolved_reason(cmd, found)
    return found, reason


class ClassificationTest(unittest.TestCase):
    def test_no_effect_inspects_the_original_cwd(self):
        for cmd in NO_EFFECT:
            with self.subTest(cmd=cmd):
                found, reason = _reading(cmd)
                self.assertIsNone(reason)
                self.assertEqual(len(found), 1)
                self.assertEqual((found[0].cd_steps, found[0].cd, found[0].cd_unresolved), ((), None, None))

    def test_sure_cd_is_composed(self):
        for cmd, steps in SURE:
            with self.subTest(cmd=cmd):
                found, reason = _reading(cmd)
                self.assertIsNone(reason)
                self.assertEqual(len(found), 1)
                self.assertEqual((found[0].cd_steps, found[0].cd_unresolved), (steps, None))

    def test_maybe_stops(self):
        for cmd in MAYBE:
            with self.subTest(cmd=cmd):
                found, reason = _reading(cmd)
                self.assertTrue(reason or any(inv.cd_unresolved for inv in found))

    def test_sure_absolute_cd_after_an_unsure_one_settles_it(self):
        for cmd in (f"true || cd a; cd /abs; {_GH}", f"(cd a); cd /abs; {_GH}", f"f() {{ :; }}; {_GH}"):
            with self.subTest(cmd=cmd):
                found, reason = _reading(cmd)
                self.assertIsNone(reason)
                self.assertIsNone(found[0].cd_unresolved)

    def test_each_invocation_gets_its_own_scope(self):
        found = find_invocations("(cd /x && gh pr create --base m1) && gh pr ready m2; cd /y; gh pr ready m3")
        self.assertEqual([i.cd_steps for i in found], [("/x",), (), ("/y",)])
        self.assertEqual([i.cd_unresolved for i in found], [None, None, None])

    def test_cd_in_a_loop_is_stopped_only_outside_a_subshell(self):
        found = find_invocations(f"for i in 1; do (cd a && {_GH}); done")
        self.assertEqual((found[0].cd_steps, found[0].cd_unresolved), (("a",), None))
        self.assertIsNotNone(find_invocations(f"for i in 1; do cd a && {_GH}; done")[0].cd_unresolved)

    def test_brace_in_a_list_opens_at_its_own_depth(self):
        # `{` の直後の括弧に入ってから block を積むと、括弧を閉じたときに一緒に消える
        self.assertIsNotNone(find_invocations(f"true | {{ (false); cd a; }}\n{_GH}")[0].cd_unresolved)
        self.assertIsNotNone(find_invocations(f"{{ (cd a); cd b; }} | cat; {_GH}")[0].cd_unresolved)

    def test_else_marks_the_branch_that_moved(self):
        self.assertIsNotNone(find_invocations(f"if true; then cd a; elif false; then {_GH}; fi")[0].cd_unresolved)
        # 別の分岐で動いていなければ止めない
        self.assertIsNone(find_invocations(f"if true; then true; else {_GH}; fi")[0].cd_unresolved)

    def test_stray_closing_words_are_ignored(self):
        # 対応する開きの無い fi / done / } は読みを変えない (引数でない位置に置かれた形を含む)
        for cmd in (f"cd a; fi; {_GH}", f"cd a; done; {_GH}", f"cd a; }}; {_GH}", f"cd a; else true; {_GH}"):
            with self.subTest(cmd=cmd):
                self.assertEqual(find_invocations(cmd)[0].cd_steps, ("a",))

    def test_case_ends_at_esac(self):
        inv = find_invocations(f"case a in a) true;; esac; cd a; {_GH}")[0]
        self.assertEqual((inv.cd_steps, inv.cd_unresolved), (("a",), None))

    def test_expansion_command_word_without_cd_is_left_alone(self):
        # コマンド語の展開が空だと後ろの語がコマンドになり `&&` の後ろが走らないので、実シェルの表には載せない
        for cmd in (
            f"$PY -m pytest && {_GH}",
            f'"$SCRIPT" --check && {_GH}',
            f"$(which python3) -m pytest && {_GH}",
            f"$(git rev-parse --show-toplevel)/x.sh && {_GH}",
        ):
            with self.subTest(cmd=cmd):
                found, reason = _reading(cmd)
                self.assertIsNone(reason)
                self.assertEqual((found[0].cd_steps, found[0].cd_unresolved), ((), None))


# 確かでない cd の後ろで、走りうる cwd を数え上げる引数の並び (Invocation.cd_history)。括弧の中・パイプの左・`env` の後の
# cd も足す (候補が増えるのは止める側)
LISTED = (
    (f"git push && cd a; {_GH}", ("a",)),
    (f"[ -d a ] && cd a; {_GH}", ("a",)),
    (f"cd a || cd b; {_GH}", ("a", "b")),
    (f"cd a || cd /tmp; {_GH}", ("a", "/tmp")),
    (f"true | cd a; {_GH}", ("a",)),
    (f"if false; then cd a; fi; {_GH}", ("a",)),
    (f"cd a && true & {_GH}", ("a",)),
    (f"(cd a); cd b; {_GH}", ("a", "b")),
    (f"cd a | cat; cd b; {_GH}", ("a", "b")),
    (f"env cd a; cd b; {_GH}", ("a", "b")),
    (f"git push && cd ./a && cd ~; {_GH}", ("./a", "~")),
    (f"git push && cd ~/a; {_GH}", ("~/a",)),
    (f"cd a && cd b && {_GH}", ("a", "b")),
    (f"(cd a; {_GH})", ("a",)),
    # パスの途中の cd・`--cd` などは cd の語ではない
    (f"git push && cd /x/cd/y; {_GH}", ("/x/cd/y",)),
    (f"git push --cd cd-x abcd && cd a; foo cd/x x/cd; {_GH}", ("a",)),
    # `/` を含む展開の語は外部コマンド (cd にならない)
    (f'git push && cd a; "$V"/make; {_GH}', ("a",)),
)

# 数え上げない (行き先を引数の並びから出せない)。止める
UNLISTED = (
    # 引数なし ($HOME)、zsh の `cd a b` ($PWD の置き換え)、ループの中 (何度も走る)
    f"git push && cd; {_GH}",
    f"git push && cd a b; {_GH}",
    f"for i in 1; do cd a; done; {_GH}",
    # 語の並びで cd と読まない移動・関数・case・CDPATH
    f"git push && chdir a; {_GH}",
    f"git push && $x cd a; {_GH}",
    f"case a in a) cd a;; esac; {_GH}",
    f"f() {{ cd a; }}; git push && cd b; {_GH}",
    f"CDPATH=/tmp; git push && cd a; {_GH}",
    f"CDPATH+=/tmp; git push && cd a; {_GH}",
    f"cdpath+=(/tmp); git push && cd a; {_GH}",
    f"HOME+=/x; git push && cd ~; {_GH}",
    # 展開・glob・オプション・スタック・OLDPWD・`~user`
    f'git push && cd "$WT"; {_GH}',
    f"git push && cd a*; {_GH}",
    f"git push && cd a?; {_GH}",
    f"git push && cd [ab]; {_GH}",
    f"git push && cd {{a,b}}; {_GH}",
    f"git push && cd -; {_GH}",
    f"git push && cd +1; {_GH}",
    f"git push && cd =x; {_GH}",
    f"git push && cd ~-; {_GH}",
    f"git push && cd ~+/a; {_GH}",
    f"git push && cd ~other/a; {_GH}",
    # 読まなかった cd の語 (引用の中・trap の本文。DEBUG の trap は各コマンドの前に走る。引用と行の継続は外して数える)
    f"trap 'cd /x' EXIT; git push && cd a; {_GH}",
    f'git push && cd a; echo "cd b"; {_GH}',
    f"trap 'c\"\"d /x' DEBUG; git push && cd a; {_GH}",
    f"trap 'c\\\nd /x' DEBUG; git push && cd a; {_GH}",
    # 今の shell で別のコードを走らせる語・展開で決まるコマンド語
    f'eval "$X"; git push && cd a; {_GH}',
    f". ./env.sh; git push && cd a; {_GH}",
    f"source ./env.sh; git push && cd a; {_GH}",
    f"builtin source ./env.sh; git push && cd a; {_GH}",
    f"(. ./env.sh); git push && cd a; {_GH}",
    f"c=c; ${{c}}d /x; git push && cd a; {_GH}",
    f"git push && cd a; `foo`; {_GH}",
)


class CdHistoryTest(unittest.TestCase):
    def test_every_cd_is_listed_in_order(self):
        for cmd, want in LISTED:
            with self.subTest(cmd=cmd):
                found, reason = _reading(cmd)
                self.assertIsNone(reason)
                self.assertEqual(len(found), 1)
                self.assertEqual(found[0].cd_history, want)

    def test_moves_that_cannot_be_listed(self):
        for cmd in UNLISTED:
            with self.subTest(cmd=cmd):
                found, reason = _reading(cmd)
                self.assertIsNone(reason)
                self.assertEqual(len(found), 1)
                self.assertIsNotNone(found[0].cd_unresolved)
                self.assertIsNone(found[0].cd_history)

    def test_a_move_the_tracker_cannot_read_is_not_listed(self):
        # 語の並びで読めない移動 (unsure_cd) の後は、読んだ cd の引数だけでは行き先が出ない
        tracker = command._CdTracker([])
        tracker.seen.append("a")
        self.assertEqual(tracker.history(), ("a",))
        tracker.unsure_cd()
        self.assertIsNone(tracker.history())

    def test_a_paren_left_open_is_not_listed(self):
        # 括弧が閉じないまま括弧の中で gh を読む: 括弧の読みがずれていて、どの cd が効くか決まらない
        found = find_invocations(f"git push && (cd a; {_GH}")
        self.assertEqual(len(found), 1)
        self.assertIsNone(found[0].cd_history)
        self.assertEqual(find_invocations(f"git push && (cd a; {_GH})")[0].cd_history, ("a",))

    def test_listable_words(self):
        for arg, want in (
            ("a", True), ("a/b", True), ("/x", True), ("./a", True), ("..", True), ("~", True), ("~/a", True),
            ("C:\\Users\\me", True), ("/c/Users", True), ("", True),
            ("$X", False), ("`x`", False), ("-", False), ("-P", False), ("a*", False), ("a?", False), ("[a]", False),
            ("{a,b}", False), ("+1", False), ("=x", False), ("~-", False), ("~+", False), ("~1", False), ("~user/a", False),
        ):
            with self.subTest(arg=arg):
                self.assertEqual(command._listable(arg), want)


class QuotedPunctuationTest(unittest.TestCase):
    def test_unbalanced_brace_expansion_is_not_a_paren(self):
        # zsh は `${x#(}` で止まるので、実シェルの表には載せない (bash は a で走る)
        for cmd in (f"foo ${{x#(}}; cd a; foo ${{x%)}}; {_GH}", f"(cd a; foo ${{x%)}}; {_GH})"):
            with self.subTest(cmd=cmd):
                self.assertEqual(find_invocations(cmd)[0].cd_steps, ("a",))

    def test_heredoc_in_a_substitution_does_not_shift_the_reading(self):
        # 本文の括弧と引用符で置換の範囲を読み違えると、後ろの cd の読みがずれる (本文の終わりはシェルで割れるので実シェルの表には載せない)
        cmd = f"foo \"$(cat <<'E'\nsay \")\" (\nE\n)\"; cd a; foo \"$(foo \"(\")\" && {_GH}"
        try:
            found = find_invocations(cmd)
            command._tokens(command._strip_for_parsing(cmd))
        except ValueError as e:
            self.fail(f"読み違えて引用符が閉じない: {e}")
        self.assertEqual([inv.cd_steps for inv in found], [("a",)])
        # 本文の括弧で括弧の読みが閉じなくても、その手前で読んだ gh は止めない
        inv = find_invocations(f"cd a && {_GH} --body \"$(cat <<'E'\nsay \"(hi\"\nE\n)\"")[0]
        self.assertEqual((inv.cd_steps, inv.cd_unresolved), (("a",), None))

    def test_words_are_replaced(self):
        for text, want in (
            ("foo ')' bar", ["foo", "_q_", "bar"]),
            ('foo ")" bar', ["foo", "_q_", "bar"]),
            ("foo \\) bar", ["foo", "_q_", "bar"]),
            ("foo ')'')' \\;\\;", ["foo", "_q_", "_q_"]),
            ("foo '' ')'", ["foo", "", "_q_"]),
            ("foo >')'", ["foo", ">", "_q_"]),
            ("foo ')'>f", ["foo", "_q_", ">", "f"]),
            ("(foo ')')", ["(", "foo", "_q_", ")"]),
            ("foo $(')')", ["foo", "$", "(", "_q_", ")"]),
            ("foo ';' a", ["foo", "_q_", "a"]),
            ("foo '\n' a", ["foo", "_q_", "a"]),
            ("foo ${x#(} a", ["foo", "_q_", "a"]),
            # `'...'` の `\` は文字。引用の外の `\"` は引用を開かない
            ("foo 'a\\' ')'", ["foo", "a\\", "_q_"]),
            ('foo \\" \')\' \\"', ["foo", '"', "_q_", '"']),
        ):
            with self.subTest(text=text):
                self.assertEqual(command._tokens(text), want)

    def _mask(self, text: str) -> str:
        try:
            return command._mask_quoted_punct(text)
        except ValueError as e:
            self.fail(f"cwd を変えうる語が無いのに止めた: {e}")

    def test_inner_punctuation_is_replaced_only_without_a_word_that_may_move(self):
        # cwd を変えうる語が無ければ検査先を取り違えないので、これまでどおり置き換える
        self.assertEqual(self._mask('"$(a ")")"'), '"$(a "_")"')
        for text in ('"$(a ")")"; cd b', 'cd b; "$(a ")")"', '"$(a ")")"; chdir b', '"$(c\\d ")")"'):
            with self.subTest(text=text), self.assertRaises(ValueError):
                command._mask_quoted_punct(text)
        # 例外は hook の外に漏れず、「解析できない」で止まる
        cmd = f'(cd a; X="$(foo ")")"; {_GH})'
        found = find_invocations(cmd)
        self.assertEqual([inv.parsed for inv in found], [False])
        self.assertIsNotNone(unresolved_reason(cmd, found))
        self.assertFalse(command._names_dir_changer(cmd))
        # 同じ形に cwd を変えうる語が無ければ止めない
        for cmd in (f'X="$(git log --format="%h (%s)" -1)"; {_GH}', f'foo "$(foo ")")"; {_GH}'):
            with self.subTest(cmd=cmd):
                found = find_invocations(cmd)
                self.assertIsNone(unresolved_reason(cmd, found))
                self.assertEqual([inv.cd_steps for inv in found], [()])

    def test_character_after_an_escape_does_not_start_a_word(self):
        self.assertEqual(command._tokens("foo a\\;')' b"), ["foo", "a;)", "b"])
        self.assertEqual(command._mask_quoted_punct("a\\(')' b"), "a\\(')' b")

    def test_others_are_left_as_they_are(self):
        for text in (
            "foo '' \"\" a",
            "foo ')'a",
            "foo a')'",
            "foo '; '",
            "foo 'a ')",
            "foo \"a ')' b\"",
            "foo \"$(foo ')')\"",
            "foo \"$(foo)\"",
            "foo ${x:-$(a)} ${x:-(a)}",
            "foo $'a)' $'\\\\'",
            "foo $'a",
            "foo 'a",
            'foo "a',
            "foo \\",
            "foo \"$(cat <<'E'\nsay \")\" (\nE\n)\"",
        ):
            with self.subTest(text=text):
                self.assertEqual(command._mask_quoted_punct(text), text)

    def test_escaped_quote_in_ansi_string_is_not_read(self):
        # shlex は `\'` で引用を閉じるので、後ろの引用符の対応がずれる
        for text in ("foo $'a\\'b'", "$'\\''", "\"$(foo $'\\'')\""):
            with self.subTest(text=text), self.assertRaises(ValueError):
                command._mask_quoted_punct(text)
        for cmd in (f"foo $'a\\'b' $'c\\'d'; cd a; {_GH}", f"foo $'\\'' $'\\''; (cd a; {_GH})"):
            with self.subTest(cmd=cmd):
                self.assertIsNotNone(unresolved_reason(cmd, find_invocations(cmd)))
        # 二重引用符の中の `$'` は文字なので止めない
        cmd = f"foo \"$'a\\'b\"; cd a; {_GH}"
        self.assertEqual(find_invocations(cmd)[0].cd_steps, ("a",))

    def test_only_the_inner_double_quotes_are_replaced(self):
        for text, want in (
            ('"$(a `b ")"` c ")")"', '"$(a `b "_"` c "_")"'),
            # 置換の中の backtick の `)` は置換を閉じない
            ('"$(a `b )` ")")"', '"$(a `b )` "_")"'),
            ('"$(a `b )`) ")"', '"$(a `b )`) ")"'),
            ('"$(a ")" b)"', '"$(a "_" b)"'),
            ('"$(a "x;y" b)"', '"$(a "x_y" b)"'),
            ('"`a ")"`"', '"`a "_"`"'),
            # さらに内側は shlex も二重引用符の中と読む
            ('"$(a "$(b ")")")"', '"$(a "$(b ")")")"'),
            # 閉じた置換の後ろは外側の二重引用符
            ('"$(a) ) ;"', '"$(a) ) ;"'),
            ('"$(a ((b)) c ")")"', '"$(a ((b)) c "_")"'),
        ):
            with self.subTest(text=text):
                self.assertEqual(self._mask(text), want)

    @_testutil.timing_test
    def test_many_words_take_linear_time(self):
        tokens = ("')' ", "')'", "''", "\\( ", "\\(", '"$(', '$("', "${x#(} ", "${", "$'", '`"', '"(', "')'x ", '"$(a ";" b)" ')
        _testutil.assert_linear(
            self, "from command import _mask_quoted_punct as mask", "mask(s)", {tok: ("", tok, "x") for tok in tokens},
        )


class SeparatorTest(unittest.TestCase):
    def test_newline_after_an_operator_keeps_the_operator(self):
        for text, kind in (
            ("a &&\nb", "and"),
            ("a && \nb", "and"),
            ("a &&  \n\n b", "and"),
            ("a || \nb", "or"),
            ("a | \nb", "pipe"),
            ("a & \nb", "bg"),
            ("a; \nb", "seq"),
            ("a\n\nb", "seq"),
        ):
            with self.subTest(text=text):
                segments = command._segments(command._tokens(text))
                self.assertEqual(segments[1].before, kind)

    def test_comment_after_an_operator_keeps_the_operator(self):
        stripped = command._strip_for_parsing("a && # it is\nb")
        self.assertEqual(command._segments(command._tokens(stripped))[1].before, "and")

    def test_end_depth_is_the_lowest_depth_of_the_separator(self):
        segments = command._segments(command._tokens("(a);(b)"))
        self.assertEqual(segments[0].end_depth, 0)
        self.assertEqual(segments[1].depths[0], 1)


class ExpansionCommandWordTest(unittest.TestCase):
    def test_pr_operation_after_an_expansion_stops(self):
        for prefix in (
            "$x ",
            "${x} ",
            '"$x" ',
            '"${x}" ',
            "${x}${y} ",
            "$x$y ",
            "x$y ",
            "$x/y ",
            "$(true) ",
            "$(p q) ",
            "`true` ",
            "`p q` ",
            "${x:-a b} ",
            "${x:-${y}} ",
            "$(true $(true)) ",
            '"$@" ',
            "$@ ",
            "$* ",
            "$x $y ",
            "A=1 $x ",
            "time ${x} ",
            "2>&1 $x ",
        ):
            for start in ("", "true && ", "true; ", "true\n", "(", "{ ", "if true; then "):
                cmd = f"{start}{prefix}gh pr create --fill"
                with self.subTest(cmd=cmd):
                    self.assertIsNotNone(unresolved_reason(cmd, find_invocations(cmd)))

    def test_pr_operation_after_an_expansion_in_a_double_quoted_substitution_stops(self):
        # 二重引用符の中は構文解析が読まないので、前置きの展開を安全網が数える
        for prefix in ("$x", "${x}", "$(a b)", "a$x", "$x-y", "$x$y", '"$x"'):
            cmd = f'echo "$({prefix} gh pr create)"'
            with self.subTest(cmd=cmd):
                self.assertIsNotNone(unresolved_reason(cmd, find_invocations(cmd)))

    def test_expansion_in_an_argument_is_left_alone(self):
        for cmd in (
            "echo $x gh pr create",
            "echo ${x} gh pr create",
            "echo $(p) gh pr create",
            "gh pr view $x",
            "$x gh pr view",
            "$x gh pr list",
            "true && ${x} gh auth status",
        ):
            with self.subTest(cmd=cmd):
                self.assertIsNone(unresolved_reason(cmd, find_invocations(cmd)))

    def test_undo_after_an_expansion_is_not_counted(self):
        for cmd in ("$x gh pr ready --undo", '"$@" gh pr ready --undo', "${x:-${y}} gh pr ready --undo"):
            with self.subTest(cmd=cmd):
                self.assertIsNone(unresolved_reason(cmd, find_invocations(cmd)))

    @_testutil.timing_test
    def test_many_expansions_take_linear_time(self):
        tokens = ("$x ", "${x} ", "$x$x", "`a` ", "a$x", "$(a)", "$x;", "$x&", '"$x"')
        _testutil.assert_linear(
            self,
            "from command import find_invocations, unresolved_reason",
            "unresolved_reason(s, find_invocations(s))",
            {tok: ("gh pr create; ", tok, " make gh pr") for tok in tokens},
        )


class WrapperOptionTest(unittest.TestCase):
    def test_pr_operation_after_a_wrapper_with_options_stops(self):
        for cmd in (
            "env -i gh pr create",
            "env -u Q gh pr create",
            "env -- gh pr create",
            "command -- gh pr create",
            "command -p gh pr create",
            "nohup -- gh pr create",
            "time -p gh pr ready",
            "exec -- gh pr create",
        ):
            with self.subTest(cmd=cmd):
                self.assertIsNotNone(unresolved_reason(cmd, find_invocations(cmd)))

    def test_pr_operation_in_a_case_arm_stops(self):
        for cmd in ("case a in a) gh pr create;; esac", "case a in b) true;; c) gh pr ready 3;; esac"):
            with self.subTest(cmd=cmd):
                self.assertIsNotNone(unresolved_reason(cmd, find_invocations(cmd)))
        # 分岐の中で行を分けた gh は語の並びで読める
        self.assertIsNone(unresolved_reason("case a in a)\ngh pr create;; esac", find_invocations("case a in a)\ngh pr create;; esac")))

    def test_other_gh_commands_after_a_wrapper_are_left_alone(self):
        for cmd in ("env -i gh pr view", "command -p gh auth status", "case a in a) gh pr view;; esac"):
            with self.subTest(cmd=cmd):
                self.assertIsNone(unresolved_reason(cmd, find_invocations(cmd)))


class DirChangerWordTest(unittest.TestCase):
    def test_every_prefixed_form_stops(self):
        for cmd in (
            f"pushd a; {_GH}",
            f"if pushd a; then {_GH}; fi",
            f"command pushd a; {_GH}",
            f"Y=1 pushd a; {_GH}",
            f"'pushd' a; {_GH}",
            f'"pushd" a; {_GH}',
            f"p\\ushd a; {_GH}",
            f"! pushd a; {_GH}",
            f"time pushd a; {_GH}",
            f"`pushd a`; {_GH}",
            f"X=$(pushd a); {_GH}",
            f"{_GH}; pushd a",
            f"popd; {_GH}",
            f"if popd; then {_GH}; fi",
            f"command popd; {_GH}",
            f"`popd`; {_GH}",
        ):
            with self.subTest(cmd=cmd):
                self.assertIn("pushd / popd", unresolved_reason(cmd, find_invocations(cmd)) or "")

    def test_words_that_only_contain_it_are_left_alone(self):
        for cmd in (f"{_GH} --title 'fix pushd handling'", f"echo pushdown; {_GH}", "pushd a"):
            with self.subTest(cmd=cmd):
                self.assertIsNone(unresolved_reason(cmd, find_invocations(cmd)))

    def test_unparsable_command_does_not_raise(self):
        try:
            self.assertFalse(command._names_dir_changer("echo 'a"))
        except ValueError as e:
            self.fail(f"例外が漏れた: {e}")


class WindowsPathReadingTest(unittest.TestCase):
    """Windows のパスの綴りの読み。読みは文字列だけで決まるので、どの OS でも確かめられる。"""

    def test_steps_follow_the_shell_quoting(self):
        for cmd, step in (
            ('cd "C:\\Users\\me"; ', "C:\\Users\\me"),
            ("cd 'C:\\Users\\me'; ", "C:\\Users\\me"),
            ("cd C:\\\\Users\\\\me; ", "C:\\Users\\me"),
            ("cd C:/Users/me; ", "C:/Users/me"),
            ("cd D:/other; ", "D:/other"),
            # 引用なしの `\` はシェルが外す
            ("cd C:\\Users\\me; ", "C:Usersme"),
        ):
            with self.subTest(cmd=cmd):
                found = find_invocations(cmd + _GH)
                self.assertEqual([inv.cd_steps for inv in found], [(step,)])
                self.assertIsNone(found[0].cd_unresolved)


# 表の読みは文字列だけで決まり、上の表のテストが Windows でも走る。ここは実シェルとの突き合わせで、シェルの文法は同じ。
# Windows の CI では偽の gh が 1 度も走らない (実際の集合が全件空)。原因は未切り分けだが、製品のコードは通らない
@unittest.skipIf(os.name == "nt", "Windows の CI では偽の gh が走らない")
@unittest.skipUnless(shutil.which("bash"), "bash が無い")
class RealShellTest(unittest.TestCase):
    """読みが実際の $PWD と合うことを、手元のシェルで確かめる。"""

    def setUp(self):
        # 読み (in-process) は外側の CDPATH を見て、相対の cd を「行き先が決まらない」にする。実シェル側の env は
        # `ran_batch` が明示して組むので、ここで外すのは読みの側だけ
        env = mock.patch.dict(os.environ)
        env.start()
        self.addCleanup(env.stop)
        for name in _testutil.HOOK_ENV_DROP:
            os.environ.pop(name, None)
        self._tmp = tempfile.TemporaryDirectory()
        self.top = Path(os.path.realpath(self._tmp.name))
        self.fake = self.top / "fake"
        self.fake.mkdir()
        for name, body in {"gh": 'echo "$PWD" >> "$GHLOG"', "git": ":", "make": ":", "foo": ":"}.items():
            path = self.fake / name
            # RC で git / make / foo の終了コードを変える (既定は成功)
            path.write_text(f"#!/bin/sh\n{body}\nexit ${{RC:-0}}\n")
            path.chmod(0o755)
        self.start = self.top / "w" / "start"
        (self.start / "a" / "b").mkdir(parents=True)
        (self.start / "b").mkdir()
        self.shells = [[s, *flags] for s, flags in (("bash", []), ("zsh", ["-f"])) if shutil.which(s)]

    def tearDown(self):
        self._tmp.cleanup()

    def ran_batch(self, shell: list[str], cases: list[tuple[str, int]], start: Path | None = None) -> list[list[str]]:
        """cases ([(cmd, rc)]) を、シェルを 1 回だけ起動して流す。ケースごとに、偽の gh が走った dir (`$PWD`) の記録を cases の順に返す。

        1 ケース 1 プロセスだと、シェルの起動 (1 回約 10 ms) がケース数 (数百) の分だけかかる。ケースごとに subshell を開き、
        その中で GHLOG と RC を足して `eval` する (変数・cd・背景ジョブはケースの外に漏れない。構文の誤りも eval の中で止まる)。
        script の親シェルは cd せず、起点を cwd にして起動する (zsh は起動時に OLDPWD を持ち、bash 3.2 は持たない。親で cd すると
        `cd -` や `~-` の読みが変わる)。script に変数は定義しない (表のコマンドは未定義の `$x` `$WT` などを前提にしている)。
        """
        logs = Path(tempfile.mkdtemp(dir=self.top, prefix="batch-"))
        done = logs / "done"
        lines = []
        for i, (cmd, rc) in enumerate(cases):
            # 親のシェルが i 番目の subshell の後まで生きていた印。途中のケースが親を終わらせると後ろのケースの記録は空になり、
            # 部分集合の assert (空は常に通る) が黙って通るので、全ケースを流し終えたことを確かめる
            lines.append(
                f"( export GHLOG={shlex.quote(str(logs / f'{i}.log'))} RC={rc}; eval {shlex.quote(cmd)}; wait ); "
                f"echo {i} >> {shlex.quote(str(done))}"
            )
        env = {"PATH": f"{self.fake}:/usr/bin:/bin", "HOME": str(self.top)}
        subprocess.run(
            [*shell, "-c", "\n".join(lines) + "\n"], cwd=start or self.start, env=env, stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=120,
        )
        finished = done.read_text().split() if done.exists() else []
        self.assertEqual(finished, [str(i) for i in range(len(cases))], f"{shell[0]} のバッチが全ケースを流し終えていない")
        out = []
        for i in range(len(cases)):
            log = logs / f"{i}.log"
            out.append(log.read_text().split("\n")[:-1] if log.exists() else [])
        return out

    def test_listed_dirs_hold_every_real_cwd(self):
        # 数え上げた候補 (__main__._possible_dirs) に、実際に gh が走った dir が必ず入る。候補がどれも plugin repo でなければ
        # hook は通すので、漏れると plugin repo で検査せずに走る。前のコマンドの成否 (RC) と dir の有無を変えて流す
        entry = _load_entry()
        bare = self.top / "w" / "bare"  # a も b も無い
        bare.mkdir()
        checked = 0
        listed_by_start: dict[Path, list[tuple[str, set[str]]]] = {self.start: [], bare: []}
        for cmd in (*MAYBE, *(c for c, _ in LISTED)):
            found, reason = _reading(cmd)
            if reason or len(found) != 1 or found[0].cd_unresolved is None or found[0].cd_history is None:
                continue
            for start in (self.start, bare):
                with mock.patch.dict(os.environ, {"HOME": str(self.top)}):
                    dirs = entry._possible_dirs(start, found[0].cd_history)
                if dirs is None:
                    continue
                listed_by_start[start].append((cmd, {os.path.realpath(d) for d in dirs}))
                checked += 1
        self.assertGreater(checked, 30)
        # 実シェルはシェル x 起点ごとに 1 回だけ起動する (ケースごとの起動は ran_batch が束ねる)
        for shell in self.shells:
            for start, entries in listed_by_start.items():
                cases = [(cmd, rc) for cmd, _ in entries for rc in (0, 1)]
                results = self.ran_batch(shell, cases, start)
                for (cmd, rc), got, (_, listed) in zip(cases, results, (e for e in entries for _ in (0, 1))):
                    with self.subTest(cmd=cmd, start=start.name, shell=shell[0], rc=rc):
                        self.assertLessEqual({os.path.realpath(p) for p in got}, listed)

    def test_a_place_made_by_an_earlier_command_is_not_missed(self):
        # hook の時点で無い行き先も、同じコマンドの前のほう (mkdir / git clone / git worktree add) が作ると shell はそこに入る。
        # 候補を挙げるなら実際に gh が走った dir を含まなければならない (hook の時点で無い行き先を外すと、ここで漏れる)
        git = shutil.which("git")
        if git is None:
            self.skipTest("git が無い")
        entry = _load_entry()
        world = self.top / "w" / "made"  # hook の cwd (repo の外)
        world.mkdir()
        src = _testutil.make_marketplace(self.top / "w" / "src", ["alpha"])
        wt = self.top / "w" / "wt"
        ghonly = self.top / "ghonly"  # 偽の gh だけを置き、git は本物を使う
        ghonly.mkdir()
        (ghonly / "gh").write_text('#!/bin/sh\necho "$PWD" >> "$GHLOG"\n')
        (ghonly / "gh").chmod(0o755)
        log = self.top / "gh-made.log"
        env = {
            **_testutil.HERMETIC_GIT_ENV, "PATH": f"{ghonly}:{os.path.dirname(git)}:/usr/bin:/bin", "GHLOG": str(log),
            "HOME": str(self.top), "GIT_CEILING_DIRECTORIES": str(self.top),
        }

        def clean():
            for d in (world / "made", world / "mp", src / "newsub", wt):
                shutil.rmtree(d, ignore_errors=True)
            subprocess.run([git, "-C", str(src), "worktree", "prune"], env=env, capture_output=True, check=False)
            subprocess.run([git, "-C", str(src), "branch", "-D", "feat"], env=env, capture_output=True, check=False)
            log.unlink(missing_ok=True)

        for cmd, place in (
            (f"mkdir -p made && cd made; {_GH}", world / "made"),
            (f"mkdir -p made; true && cd made; {_GH}", world / "made"),
            (f"git clone -q {src} mp && cd mp; {_GH}", world / "mp"),
            (f"git clone -q {src} mp && cd mp || exit 1; {_GH}", world / "mp"),
            (f"if [ -d mp ]; then cd mp; else git clone -q {src} mp && cd mp; fi; {_GH}", world / "mp"),
            (f"mkdir -p {src}/newsub && cd {src}/newsub; {_GH}", src / "newsub"),
            (f"git -C {src} worktree add -q {wt} -b feat && cd {wt}; {_GH}", wt),
        ):
            found, reason = _reading(cmd)
            with self.subTest(cmd=cmd):
                self.assertIsNone(reason)
                self.assertEqual(len(found), 1)
                self.assertIsNotNone(found[0].cd_unresolved)
                self.assertIsNotNone(found[0].cd_history)
                clean()  # hook の時点: 行き先はまだ無い
                with mock.patch.dict(os.environ, {"HOME": str(self.top)}):
                    dirs = entry._possible_dirs(world, found[0].cd_history)
                listed = None if dirs is None else {os.path.realpath(d) for d in dirs}
            for shell in self.shells:
                with self.subTest(cmd=cmd, shell=shell[0]):
                    clean()
                    subprocess.run(
                        [*shell, "-c", cmd], cwd=world, env=env, stdin=subprocess.DEVNULL,
                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=30,
                    )
                    ran = log.read_text().split("\n")[:-1] if log.exists() else []
                    # 前のコマンドが dir を作り、shell はそこで gh を走らせた (この世界が意図どおりであること)
                    self.assertEqual([os.path.realpath(p) for p in ran], [os.path.realpath(place)])
                    if listed is not None:
                        self.assertIn(os.path.realpath(place), listed)
        clean()

    def test_no_effect_runs_in_the_original_cwd(self):
        for shell in self.shells:
            results = self.ran_batch(shell, [(cmd, 0) for cmd in NO_EFFECT])
            for cmd, got in zip(NO_EFFECT, results):
                with self.subTest(cmd=cmd, shell=shell[0]):
                    self.assertEqual(set(got), {str(self.start)})

    def test_sure_runs_in_the_composed_dir(self):
        for shell in self.shells:
            results = self.ran_batch(shell, [(cmd, 0) for cmd, _ in SURE])
            for (cmd, steps), got in zip(SURE, results):
                want = self.start
                for step in steps:
                    want = want / step
                with self.subTest(cmd=cmd, shell=shell[0]):
                    self.assertEqual(set(got), {str(want)})


if __name__ == "__main__":
    unittest.main()
