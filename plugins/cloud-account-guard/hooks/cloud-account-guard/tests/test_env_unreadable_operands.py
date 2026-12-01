"""option の無い `env` の引数に名前=値と読めない語がある形の、後ろの CLI を照合する (v0.36.10)。

`env $(cat .env | xargs) aws s3 rm s3://b/k` は、0.36.8 までは `$(cat .env | xargs) aws ...` が候補になり、どの CLI
にも一致しなかった (期待値を登録した service でも照合されず、固定のある世界でも固定の判定が無く通っていた)。実際の
シェル (bash 3.2 / zsh -f) では、env は展開した語のうち `名前=値` の形を代入に読み、aws は `.env` の値で走る。

0.36.10 は読めない語 (`$` か backtick を含む語) を飛ばして後ろの CLI を候補にし、「どの環境変数を変えたか決められない」
印 (`UNKNOWN_ENV`) を付ける:

- 期待値を登録した service は、hook の env と読めた代入で照合する (値を読めない前置きの代入と同じ。README の守らない範囲)
- ディレクトリ単位の固定 (aws / gcloud の環境変数・firebase の `firebase use` の記録) は、どの service も固定とみなさない
- 飛ばした結果が CLI の呼び出しでない形 (`env $(x) cd sub` / `env $(x) node a.js` / `env $(x)`) と gh の呼び出しは、
  0.36.8 と同じ候補のまま
- 飛ばす読みは、飛ばさない読み (0.36.9 と同じ分解。`_ENV_OPERAND_SKIP = False`) と並べて使う
  (`extract_candidate_readings`)。0.36.9 の候補・照合の env・印は、どの形でも全部残る (`SupersetPropertyTests`)
- 代入の形の語 (`env X=$(/usr/bin/firebase deploy) aws ...`)・語の頭のリダイレクト (`env FOO=1 2>$LOG aws ...`)・
  パス付きのコマンドの語 (`env $D/aws gcloud ...` / `env $D/sudo aws ...`) は飛ばさない (印も候補も 0.36.9 と同じ)。
  置換の中のパス付き CLI の語 (`env $(/usr/bin/firebase deploy) aws ...`) は飛ばし、後ろの CLI も候補にする
"""
from __future__ import annotations

import json
import os
import random
import re
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import _testutil  # noqa: F401

from core import command_parser, workdir  # noqa: E402
from core.command_parser import (  # noqa: E402
    UNKNOWN_ENV,
    extract_candidate_readings,
    extract_candidates,
    unread_env_candidates,
)
from core.dispatcher import dispatch  # noqa: E402

_ISOLATION = None
_ISOLATION_ROOT = None


def setUpModule():
    global _ISOLATION, _ISOLATION_ROOT
    _ISOLATION_ROOT = tempfile.mkdtemp()
    _ISOLATION = _testutil.start_isolation(Path(_ISOLATION_ROOT))


def tearDownModule():
    if _ISOLATION is not None:
        _ISOLATION.stop()
    if _ISOLATION_ROOT is not None:
        shutil.rmtree(_ISOLATION_ROOT, ignore_errors=True)


AWS = "aws s3 rm s3://b/k"
ANY = workdir.ANY_ENV

# env の引数の、名前=値と読めない語 (どれも展開の結果で env が受け取る語が決まる)
UNREADABLE = [
    "$(cat .env | xargs)",
    "$(grep -v '^#' .env | xargs)",
    "`cat .env`",
    "$V",
    '"$V"',
    "${V}",
    "${N}=x",
    '"AWS_PROFILE=$P"',
    "$((1))",
    "a$(x)b",
    "$'A=1'",
    '"$(cat .env)"',
    # 二重引用符の中の置換の中の二重引用符の空白で語を切らない (`_double_quote_end`)
    '"$(printf "%s %s" a b)"',
    "${ENVS[@]}",
    # 単引用符の中の `$` も数える (多めに数える側)
    "'x$y'",
]


class _Readings(unittest.TestCase):
    def _read(self, command):
        try:
            cands = extract_candidates(command)
            unread = {c: set(k) for c, k in unread_env_candidates(command).items()}
        except Exception as e:  # noqa: BLE001
            self.fail(f"例外: {e!r}")
        return cands, unread

    def _kept(self, command):
        """飛ばさない読み (0.36.9 と同じ分解) の候補と印。"""
        with mock.patch.object(command_parser, "_ENV_OPERAND_SKIP", False):
            return self._read(command)

    def _want(self, command, cands, unread):
        """飛ばす読みの候補 `cands` と印 `unread` の後ろに、飛ばさない読みにだけある候補を足し、印の和を取ったもの
        (`extract_candidate_readings` が並べる 2 つの読み)。"""
        kept, kept_unread = self._kept(command)
        want = list(cands) + [c for c in kept if c not in cands]
        marks = {c: set(k) for c, k in unread.items()}
        for c, keys in kept_unread.items():
            marks.setdefault(c, set()).update(keys)
        return want, marks

    def _want_names(self, command, names):
        """`_want` の候補の文字列だけの形。"""
        kept, _unread = self._kept(command)
        return list(names) + [c for c, _e in kept if c not in names]


class UnreadableOperandTests(_Readings):
    def test_marker_is_the_workdir_any_env(self):
        self.assertEqual(UNKNOWN_ENV, ANY)

    def test_kept_reading_is_appended(self):
        """飛ばさない読みの候補 (0.36.9 の候補) は、飛ばす読みの候補の後ろに残る。"""
        command = f"env $(cat .env | xargs) {AWS}"
        self.assertEqual(
            self._read(command), ([(AWS, {}), (f"$(cat .env | xargs) {AWS}", {})], {AWS: {ANY}})
        )
        self.assertEqual(self._kept(command), ([(f"$(cat .env | xargs) {AWS}", {})], {}))

    def test_each_unreadable_operand(self):
        for operand in UNREADABLE:
            command = f"env {operand} {AWS}"
            with self.subTest(command=command):
                self.assertEqual(self._read(command), self._want(command, [(AWS, {})], {AWS: {ANY}}))

    def test_each_cli_name(self):
        """飛ばした後ろが CLI の名前 (gh を除く) なら候補にする。"""
        for cli in (
            "aws s3 rm s3://b/k", "gcloud run deploy x", "firebase deploy", "kubectl apply -f x.yaml",
            "wrangler deploy", "cf push",
        ):
            command = f"env $(cat .env | xargs) {cli}"
            with self.subTest(command=command):
                self.assertEqual(self._read(command), self._want(command, [(cli, {})], {cli: {ANY}}))

    def test_operands_around_assignments_and_redirects(self):
        for command, want_env in (
            (f"env $(cat .env) FOO=1 {AWS}", {"FOO": "1"}),
            (f"env FOO=1 $(cat .env) {AWS}", {"FOO": "1"}),
            # 後ろの読めた代入が env の照合に入る (env は後ろの代入を後から当てる。実測)
            (f"env $(cat .env) AWS_PROFILE=prod {AWS}", {"AWS_PROFILE": "prod"}),
            (f"env AWS_PROFILE=prod $(cat .env) {AWS}", {"AWS_PROFILE": "prod"}),
            (f"env $(cat .env) $(cat .env2) {AWS}", {}),
            (f"env $(x) FOO=1 $(y) {AWS}", {"FOO": "1"}),
            (f"env 2>/dev/null $(cat .env) {AWS}", {}),
            (f"env FOO=1 2>/dev/null $(cat .env) {AWS}", {"FOO": "1"}),
            (f"env $(x) 2>/dev/null {AWS}", {}),
            (f"env $(x) 2>/dev/null $(y) {AWS}", {}),
            # `$` を含むリダイレクトの語も、読めない語の間にあれば一緒に飛ばす (次のラウンドが剥がす)
            (f"env $(x) 2>$LOG $(y) {AWS}", {}),
            (f"env $(x) &>$L {AWS}", {}),
            (f"env  $(cat .env)  {AWS}", {}),
            (f"env\t$(cat .env)\t{AWS}", {}),
            (f"env $(cat .env) \\\n {AWS}", {}),
            (f"env $(x) env FOO=1 $(y) {AWS}", {"FOO": "1"}),
        ):
            with self.subTest(command=command):
                self.assertEqual(self._read(command), self._want(command, [(AWS, want_env)], {AWS: {ANY}}))

    def test_many_operands_in_one_round(self):
        """読めない語と代入の並びは 1 回の剥がしで全部飛ばす (語ごとに剥がしの回数 (上限 8) を使わない)。"""
        many = f"env {' '.join(f'$({c})' for c in 'abcdefghij')} {AWS}"
        self.assertEqual(self._read(many), self._want(many, [(AWS, {})], {AWS: {ANY}}))
        mixed = f"env $(a) FOO=1 $(b) $(c) FOO=2 {' '.join(f'$({c})' for c in 'defghij')} {AWS}"
        self.assertEqual(self._read(mixed), self._want(mixed, [(AWS, {"FOO": "2"})], {AWS: {ANY}}))

    def test_unreadable_assignment_after_the_operand_keeps_its_own_mark(self):
        command = f"env $(x) X=$(cat f) {AWS}"
        self.assertEqual(self._read(command), self._want(command, [(AWS, {})], {AWS: {ANY, "X"}}))
        # 置換の中のパス付きコマンドの値は 0.29.9 の読みも足す (`_LEGACY_VALUE_SEEN`)。その読みは代入の語で止まり (代入の
        # 形の語は飛ばさない)、置換の中の firebase (実際に走る) を 0.29.9 と同じく候補にする
        fb = f"firebase deploy) {AWS}"
        command = f"env $(x) X=$(/usr/bin/firebase deploy) {AWS}"
        self.assertEqual(
            self._read(command), self._want(command, [(AWS, {}), (fb, {})], {AWS: {ANY, "X"}, fb: {ANY}})
        )

    def test_path_command_in_a_substitution_operand(self):
        """置換の中のパス付きコマンドの語 (`$(/usr/bin/firebase deploy)`) は飛ばして後ろの CLI を候補にする。置換の中の
        CLI (0.36.9 が basename で候補にしていた) は、飛ばさない読みが候補に残す (実際のシェルではどちらも走る)。"""
        for operand, inner in (
            ("$(/usr/bin/firebase deploy)", "firebase deploy)"),
            ("`/usr/bin/firebase deploy`", "firebase deploy`"),
            ("$(./bin/firebase deploy)", "firebase deploy)"),
            ("$(/usr/bin/gh pr create)", "gh pr create)"),
        ):
            command = f"env {operand} {AWS}"
            with self.subTest(command=command):
                self.assertEqual(self._read(command), ([(AWS, {}), (f"{inner} {AWS}", {})], {AWS: {ANY}}))
        # 前に読めない語がある形は、0.36.9 と同じく置換の中の CLI を候補にしない (0.36.9 の候補は `$(x) ...`)
        command = f"env $(x) $(/usr/bin/firebase deploy) {AWS}"
        self.assertEqual(
            self._read(command),
            ([(AWS, {}), (f"$(x) $(/usr/bin/firebase deploy) {AWS}", {})], {AWS: {ANY}}),
        )

    def test_command_word_with_a_path_after_the_operand(self):
        """パス付きのコマンドの語 (`$D/aws` / `$D/sudo`) は env が起動するコマンドの語で、飛ばさない (後ろの `gcloud` は
        aws の引数。sudo は env を scrub する)。"""
        cand = "aws gcloud run deploy x"
        command = "env $(x) $D/aws gcloud run deploy x"
        self.assertEqual(self._read(command), self._want(command, [(cand, {})], {cand: {ANY}}))
        command = f"env $(x) FOO=1 $D/sudo {AWS}"
        self.assertEqual(self._read(command), self._want(command, [(AWS, {})], {}))

    def test_firebase_tools_and_versioned_names(self):
        """`npx firebase-tools` / `firebase@<版>` も firebase の CLI と数える (`services/firebase.py` の `_CLI`)。"""
        for command, cand in (
            ("env $(cat .env | xargs) npx firebase-tools deploy", "firebase-tools deploy"),
            ("env $(cat .env) npx firebase-tools@13 deploy", "firebase-tools@13 deploy"),
            ("env $(cat .env) firebase@13 deploy", "firebase@13 deploy"),
            ("env $(cat .env) npx -y firebase-tools deploy", "firebase-tools deploy"),
            ("env $(cat .env) pnpm dlx firebase-tools deploy", "firebase-tools deploy"),
            ("env $(cat .env) bunx firebase-tools deploy", "firebase-tools deploy"),
            ("env $(cat .env) wrangler@3 deploy", "wrangler@3 deploy"),
        ):
            with self.subTest(command=command):
                self.assertEqual(self._read(command), self._want(command, [(cand, {})], {cand: {ANY}}))

    def test_gh_token_after_the_operand_keeps_the_kept_reading(self):
        """飛ばした語の後ろの gh の token / host の代入 (`GH_TOKEN=$(y)`) は、gh の段がある heredoc の行を 0.29.9 の読みに
        回す (飛ばす読みでは、同じ行の `X=$(date) kubectl ...` を剥がさない)。kubectl は飛ばさない読みが候補に残す。"""
        k = "kubectl apply -f x.yaml"
        for first in (
            "env $(x) GH_TOKEN=$(y) wrangler deploy",
            "env $(x) GH_TOKEN=$T aws s3 cp c s3://b/k",
            "env $(x) GH_HOST=$(h) gcloud run deploy x",
        ):
            command = f"cat <<EOF && {first} && gh pr create && X=$(date) {k}\nbody\nEOF"
            with self.subTest(command=command):
                got, unread = self._read(command)
                self.assertIn((k, {}), got)
                self.assertEqual(unread.get(k), {"X"})

    def test_self_reference_after_the_operand_is_read_as_the_hook_env(self):
        """飛ばした語の後ろの自己参照の代入は、前置きの代入と同じく hook の env の値のままと読む (v0.36.5 の読み)。"""
        command = f"env $(x) AWS_PROFILE=$AWS_PROFILE {AWS}"
        with mock.patch.dict(os.environ, {"AWS_PROFILE": "dev"}):
            self.assertEqual(self._read(command), self._want(command, [(AWS, {})], {AWS: {ANY}}))

    def test_later_segments_are_read_as_before(self):
        """前のセグメントで飛ばした印を、後ろのセグメントに持ち越さない (後ろの heredoc の行の `cat` を、飛ばした
        env が起動する段と読んで読み直すと、その行の aws が消える)。"""
        command = f"env $(x) {AWS}; X=$(date) gh pr create"
        self.assertEqual(
            self._read(command),
            self._want(command, [(AWS, {}), ("gh pr create", {})], {AWS: {ANY}, "gh pr create": {"X"}}),
        )
        k2 = "aws s3 rm s3://b/k2"
        command = f"env $(x) {AWS}; cat <<EOF && env $(y) {k2}\nbody\nEOF"
        self.assertEqual(
            self._read(command),
            self._want(command, [(AWS, {}), ("cat", {}), (k2, {})], {AWS: {ANY}, k2: {ANY}}),
        )

    def test_wrappers_after_the_operand(self):
        for command, cand in (
            (f"env $(cat .env) time {AWS}", AWS),
            (f"env $(cat .env) nohup {AWS}", AWS),
            (f"env $(cat .env) command {AWS}", AWS),
            (f"env $(cat .env) exec {AWS}", AWS),
            (f"env $(cat .env) env $(cat .env2) {AWS}", AWS),
            ("env $(cat .env) npx firebase deploy", "firebase deploy"),
            ("env $(cat .env) pnpm firebase deploy", "firebase deploy"),
            ("env $(cat .env) bunx firebase deploy", "firebase deploy"),
            ("env $(cat .env) mise exec -- gcloud run deploy x", "gcloud run deploy x"),
            (f"env $(cat .env) sudo -E {AWS}", AWS),
        ):
            with self.subTest(command=command):
                self.assertEqual(self._read(command), self._want(command, [(cand, {})], {cand: {ANY}}))

    def test_sudo_after_the_operand_scrubs_the_mark(self):
        """env を scrub する sudo の後ろの CLI には、展開した値が届かない (前置きの代入と同じ)。"""
        command = f"env $(cat .env) sudo {AWS}"
        self.assertEqual(self._read(command), self._want(command, [(AWS, {})], {}))

    def test_wrappers_before_env(self):
        for command in (
            f"nohup env $(cat .env) {AWS}",
            f"time env $(cat .env) {AWS}",
            f"command env $(cat .env) {AWS}",
            f"sudo env $(cat .env) {AWS}",
            f"/usr/bin/env $(cat .env) {AWS}",
            f"\\env $(cat .env) {AWS}",
        ):
            with self.subTest(command=command):
                self.assertEqual(self._read(command), self._want(command, [(AWS, {})], {AWS: {ANY}}))

    def test_syntax_around(self):
        """(コマンド, 候補の並び, 印の付く候補)。"""
        cp = "aws s3 cp - s3://b/k"
        for command, cands, marked in (
            (f"(env $(cat .env) {AWS})", [AWS], AWS),
            (f"{{ env $(cat .env) {AWS}; }}", [AWS], AWS),
            (f"! env $(cat .env) {AWS}", [AWS], AWS),
            (f"true | env $(cat .env) {AWS}", ["true", AWS], AWS),
            (f"env $(cat .env) {AWS} | tail", [AWS, "tail"], AWS),
            (f"env $(cat .env) {AWS} &", [AWS], AWS),
            (f"cd sub && env $(cat .env) {AWS}", ["cd sub", AWS], AWS),
            (f"if true; then env $(cat .env) {AWS}; fi", ["true", AWS, "fi"], AWS),
            (f"env $(cat .env | xargs) {AWS} && aws s3 ls", [AWS, "aws s3 ls"], AWS),
            (f"env $(cat .env | xargs) {AWS}\ncd sub", [AWS, "cd sub"], AWS),
            (f"env $(x) {cp} <<EOF\nbody\nEOF", [cp], cp),
            (f"env $(x) {cp} <<'EOF'\nbody\nEOF", [cp], cp),
            # heredoc の行の別の段 (`cat` / 外のシェルが走らせる `cd sub`) は見ない
            (f"cat <<EOF && env $(cat .env) {AWS}\nbody\nEOF", ["cat", AWS], AWS),
            (f"cat <<EOF | env $(x) {AWS}\nbody\nEOF", ["cat", AWS], AWS),
            (f"env $(x) {cp} <<EOF && cd sub\nbody\nEOF", [cp, "cd sub"], cp),
        ):
            with self.subTest(command=command):
                got, unread = self._read(command)
                self.assertEqual([c for c, _e in got], self._want_names(command, cands))
                self.assertEqual(unread, self._want(command, [], {marked: {ANY}})[1])

    def test_only_the_stages_env_runs_are_marked(self):
        """heredoc の行の後ろの段は外のシェルで走る (env の値が届かない) ので印を付けない。シェル経由 wrapper に渡す
        引用符の中身は全段に付く (中身の先頭の env も全段に効くと読む。前置きの代入と同じ README の既知の制限で、
        付けすぎる側)。"""
        for command, want in (
            (
                "env $(x) aws s3 cp - s3://b/k <<EOF && aws s3 rm s3://b/k2\nbody\nEOF",
                {"aws s3 cp - s3://b/k": {ANY}},
            ),
            (
                "env $(x) watch 'aws s3 rm s3://b/k && gcloud run deploy x'",
                {"aws s3 rm s3://b/k": {ANY}, "gcloud run deploy x": {ANY}},
            ),
            (
                "watch 'env $(x) aws s3 rm s3://b/k && gcloud run deploy x'",
                {"aws s3 rm s3://b/k": {ANY}, "gcloud run deploy x": {ANY}},
            ),
            (
                "watch 'true && env $(x) aws s3 rm s3://b/k'",
                {"aws s3 rm s3://b/k": {ANY}},
            ),
        ):
            with self.subTest(command=command):
                got, unread = self._read(command)
                self.assertEqual(unread, self._want(command, [], want)[1])


class UnchangedTests(_Readings):
    """0.36.8 と同じ候補のまま (名前を読める形・option 付きの env・飛ばした後ろが CLI の呼び出しでない形・gh)。"""

    CASES = [
        # 名前を読める形 (DoD: 判定を変えない)
        (f"env FOO=bar {AWS}", [(AWS, {"FOO": "bar"})], {}),
        (f"env {AWS}", [(AWS, {})], {}),
        (f"env X=$(cat f) {AWS}", [(AWS, {})], {AWS: {"X"}}),
        (f"env AWS_PROFILE=$(cat f) {AWS}", [(AWS, {})], {AWS: {"AWS_PROFILE"}}),
        # 代入の形の語は飛ばさない。値に置換の中のパス付きコマンドがある代入は 0.29.9 の読みも足し、その読みは代入の語で
        # 止まって置換の中の CLI (実際に走る) を候補にする
        (
            "env X=$(/usr/bin/firebase deploy) aws s3 ls",
            [("aws s3 ls", {}), ("firebase deploy) aws s3 ls", {})], {"aws s3 ls": {"X"}},
        ),
        (
            "env X=`/usr/bin/firebase deploy` aws s3 ls",
            [("aws s3 ls", {}), ("firebase deploy` aws s3 ls", {})], {"aws s3 ls": {"X"}},
        ),
        (
            "env X=$(/usr/bin/aws s3 rm s3://b/k) kubectl get pods",
            [("kubectl get pods", {}), ("aws s3 rm s3://b/k) kubectl get pods", {})], {"kubectl get pods": {"X"}},
        ),
        (f"env X=$(/bin/date +%s) {AWS}", [(AWS, {}), (f"date +%s) {AWS}", {})], {AWS: {"X"}}),
        (
            "nohup env FOO=1 X=$(/usr/bin/firebase deploy) aws s3 ls",
            [("aws s3 ls", {"FOO": "1"}), ("firebase deploy) aws s3 ls", {"FOO": "1"})], {"aws s3 ls": {"X"}},
        ),
        # 0.29.9 の読みが止まった代入 (`X=$(date)`) の語も飛ばさない (飛ばすと次の代入の置換の中の CLI に印が付く)
        (
            "env X=$(date) Y=$(/usr/bin/firebase deploy) aws s3 ls",
            [("aws s3 ls", {}), ("X=$(date) Y=$(/usr/bin/firebase deploy) aws s3 ls", {})],
            {"aws s3 ls": {"X", "Y"}},
        ),
        # 語の頭のリダイレクトは env の引数ではない (次のラウンドが剥がす)
        (f"env FOO=1 2>$LOG {AWS}", [(AWS, {"FOO": "1"})], {}),
        (f'env FOO=1 >"$OUT" {AWS}', [(AWS, {"FOO": "1"})], {}),
        (f'env FOO=1 <<<"$x" {AWS}', [(AWS, {"FOO": "1"})], {}),
        (f"env FOO=1 &>$L {AWS}", [(AWS, {"FOO": "1"})], {}),
        # パス付きのコマンドの語 (env が起動するコマンドの語。0.36.9 と同じく basename に揃えて読む。後ろの gcloud は
        # aws の引数、sudo は前までの env と印を捨てる)
        ("env $D/aws gcloud run deploy x", [("aws gcloud run deploy x", {})], {}),
        ("env $HOME/bin/gh pr create", [("gh pr create", {})], {}),
        ("env $D/gh aws s3 ls", [("gh aws s3 ls", {})], {}),
        ("env $(x)/aws gcloud run deploy x", [("aws gcloud run deploy x", {})], {}),
        (f"AWS_PROFILE=prod env $D/sudo {AWS}", [(AWS, {})], {}),
        (f"env AWS_PROFILE=prod $D/sudo {AWS}", [(AWS, {})], {}),
        (f"env FOO=1 $D/nohup {AWS}", [(AWS, {"FOO": "1"})], {}),
        ("watch 'env $D/kubectl; aws s3 ls'", [("kubectl", {}), ("aws s3 ls", {})], {}),
        ("npx -c 'env $D/aws; gcloud config list'", [("aws", {}), ("gcloud config list", {})], {}),
        # option 付きの env は剥がさない (README の守らない範囲)
        (f"env -u X {AWS}", [(f"env -u X {AWS}", {})], {}),
        (f"env -i {AWS}", [(f"env -i {AWS}", {})], {}),
        (f"env -- $(x) {AWS}", [(f"env -- $(x) {AWS}", {})], {}),
        # 展開の無い引用符付きの代入は数えない (README の守らない範囲)
        (f"env 'AWS_PROFILE=prod' {AWS}", [(f"'AWS_PROFILE=prod' {AWS}", {})], {}),
        # env の引数でない位置の置換 (env を経ない・別の wrapper の後ろ)
        (f"$(x) {AWS}", [(f"$(x) {AWS}", {})], {}),
        (f"X=1 $(x) {AWS}", [(f"$(x) {AWS}", {"X": "1"})], {}),
        (f"nohup $(x) {AWS}", [(f"$(x) {AWS}", {})], {}),
        (f"time $(x) {AWS}", [(f"$(x) {AWS}", {})], {}),
        (f"env FOO=1 nohup $(x) {AWS}", [(f"$(x) {AWS}", {"FOO": "1"})], {}),
        # 飛ばした後ろが CLI の呼び出しでない
        ("env $(cat .env) cd sub", [("$(cat .env) cd sub", {})], {}),
        ("env $(cat .env) pushd sub", [("$(cat .env) pushd sub", {})], {}),
        ("env $(cat .env) node a.js", [("$(cat .env) node a.js", {})], {}),
        ("env $(cat .env) export AWS_PROFILE=prod", [("$(cat .env) export AWS_PROFILE=prod", {})], {}),
        ("env $(cat .env)", [("$(cat .env)", {})], {}),
        ("env $(cat .env) FOO=1", [("$(cat .env) FOO=1", {})], {}),
        ("env $(cat .env) sh -c 'aws s3 rm s3://b/k'", [("$(cat .env) sh -c 'aws s3 rm s3://b/k'", {})], {}),
        ("env $(x) A=1 B=$(/usr/bin/firebase deploy)", [("$(x) A=1 B=$(/usr/bin/firebase deploy)", {})], {}),
        (
            f"env $(cat .env) cd sub && {AWS}",
            [("$(cat .env) cd sub", {}), (AWS, {})], {},
        ),
        (
            "env $(x) watch 'aws s3 rm s3://b/k && echo done'",
            [("$(x) watch 'aws s3 rm s3://b/k && echo done'", {})], {},
        ),
        (
            "env $(x) watch 'cd sub && aws s3 rm s3://b/k'",
            [("$(x) watch 'cd sub && aws s3 rm s3://b/k'", {})], {},
        ),
        ("cat <<EOF && env $(x) cd sub\nbody\nEOF", [("cat", {}), ("$(x) cd sub", {})], {}),
        ("cat <<EOF && env $(x)\nbody\nEOF", [("cat", {}), ("$(x)", {})], {}),
        # 語の区切りが無い (`$(cat .env)aws` は 1 語) / 区切りの後ろは別のコマンド
        (f"env $(cat .env){AWS}", [(f"$(cat .env){AWS}", {})], {}),
        (f"env $(cat .env);{AWS}", [("$(cat .env)", {}), (AWS, {})], {}),
        # gh は 0.29.9 の読み (token / host の env を展開の結果が決めうる)
        ("env $(cat .env) gh pr create", [("$(cat .env) gh pr create", {})], {}),
        ("env $(cat .env) GH_TOKEN=x gh pr create", [("$(cat .env) GH_TOKEN=x gh pr create", {})], {}),
        ("GH_TOKEN=x env $(cat .env) gh pr create", [("$(cat .env) gh pr create", {"GH_TOKEN": "x"})], {}),
        ("cat <<EOF && env $(x) gh pr create\nbody\nEOF", [("cat", {}), ("$(x) gh pr create", {})], {}),
        # 同じセグメントの別の段は 0.36.8 と同じに読む (0.29.9 の読みに回すと `X=$(date)` で剥がすのをやめ、aws が消える)
        (
            f"watch 'env $(x) gh pr create && X=$(date) {AWS}'",
            [("$(x) gh pr create", {}), (AWS, {})], {AWS: {"X"}},
        ),
        (
            f"cat <<EOF && env $(x) gh pr create && X=$(date) {AWS}\nbody\nEOF",
            [("cat", {}), ("$(x) gh pr create", {}), (AWS, {})], {AWS: {"X"}},
        ),
        # 読み直す前に、飛ばした読みが立てた印 (gh を 0.29.9 の読みに回す印・0.29.9 の読みを足す印) を戻す。
        # 戻さないと、後ろの gh / aws を 0.29.9 の読み (`X=$(date)` で剥がすのをやめる) で読む
        (
            "cat <<EOF && env $(x) GH_TOKEN=$(y) cd sub && X=$(date) gh pr create\nbody\nEOF",
            [("cat", {}), ("$(x) GH_TOKEN=$(y) cd sub", {}), ("gh pr create", {})],
            {"gh pr create": {"X"}},
        ),
        (
            f"env $(x) X=$(/usr/bin/firebase deploy) cd sub; Z=$(date) {AWS}",
            [("$(x) X=$(/usr/bin/firebase deploy) cd sub", {}), (AWS, {})],
            {AWS: {"Z"}},
        ),
    ]

    def test_cases(self):
        for command, cands, unread in self.CASES:
            with self.subTest(command=command):
                self.assertEqual(self._read(command), (cands, unread))

    def test_gh_outside_the_env_is_still_read(self):
        """飛ばした env が起動しない段の gh は 0.29.9 の読みに回さない (同じ行の aws も照合する)。"""
        command = f"cat <<EOF && env $(x) {AWS} && gh pr create\nbody\nEOF"
        got, unread = self._read(command)
        self.assertEqual([c for c, _e in got], self._want_names(command, ["cat", AWS, "gh pr create"]))
        self.assertEqual(unread, {AWS: {ANY}})

    def test_external_cd_is_not_followed(self):
        """env が起動する `cd` は外部プログラムで、後ろの CLI は起動したディレクトリで走る (0.36.8 と同じ)。"""
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, True)
        (tmp / "sub").mkdir()
        cwd = str(tmp.resolve())
        try:
            dirs = workdir.segment_dirs(f"env $(cat .env) cd sub && {AWS}", cwd)
        except Exception as e:  # noqa: BLE001
            self.fail(f"例外: {e!r}")
        self.assertIn(AWS, dirs)
        self.assertEqual(dirs[AWS], {cwd})


class _Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.project_dir = self.tmp / "repo"
        (self.project_dir / ".git").mkdir(parents=True)
        cache_tmp = self.tmp / "cache"
        cache_tmp.mkdir()
        patcher = mock.patch.dict(
            os.environ,
            {
                "CLAUDE_PROJECT_DIR": str(self.project_dir),
                "TMPDIR": str(cache_tmp),
                "AWS_PROFILE": "dev",
                "CLOUDSDK_CORE_ACCOUNT": "a@example.com",
            },
        )
        patcher.start()
        self.addCleanup(patcher.stop)

    def _write_accounts(self, data: dict) -> None:
        d = self.project_dir / ".claude" / "cloud-account-guard"
        d.mkdir(parents=True, exist_ok=True)
        (d / "accounts.local.json").write_text(json.dumps(data), encoding="utf-8")

    def _decision(self, command):
        try:
            with mock.patch("subprocess.run", side_effect=AssertionError("CLI は起動しない")):
                result = dispatch(command, str(self.project_dir))
        except Exception as e:  # noqa: BLE001
            self.fail(f"例外: {e!r}")
        if result is None:
            return "allow", ""
        out = result["hookSpecificOutput"]
        if "permissionDecision" not in out:
            return "warn", out.get("additionalContext", "")
        return out["permissionDecision"], out.get("permissionDecisionReason", "")


# hook の env の固定 (AWS_PROFILE=dev / CLOUDSDK_CORE_ACCOUNT=a@example.com) を、env の読めない引数で上書きしうる形
OVERRIDES = [
    f"env $(cat .env | xargs) {AWS}",
    f"env `cat .env` {AWS}",
    f"env $V {AWS}",
    f'env "AWS_PROFILE=$P" {AWS}',
    f"env FOO=1 $(cat .env) {AWS}",
    f"cat <<EOF && env $(cat .env) {AWS}\nbody\nEOF",
    "env $(cat .env | xargs) gcloud run deploy x",
    "env $(cat .env) npx gcloud run deploy x",
]
# 変わらない形 (固定のまま通す)
KEPT = [
    AWS,
    f"env FOO=bar {AWS}",
    f"env {AWS}",
    f"env X=$(cat f) {AWS}",
    f"env $(cat .env) cd sub && {AWS}",
    "env FOO=bar gcloud run deploy x",
    # 名前を読める代入の値の置換・語の頭のリダイレクト・パス付きのコマンドの語 (aws は起動時の値で走る。実測)
    f"env X=$(/bin/date +%s) {AWS}",
    f"env FOO=1 2>$LOG {AWS}",
    f'env FOO=1 >"$OUT" {AWS}',
    f'env FOO=1 <<<"$x" {AWS}',
    f"env FOO=1 &>$L {AWS}",
    f"env $D/{AWS}",
]
# 読めない語の後ろの sudo とパス付きの sudo の語 (sudo が前置きの代入を scrub する。`sudo aws ...` と同じ判定。
# v0.36.11 から、env を消す sudo の後ろの CLI は起動時の env の固定で通さないので、`sudo aws ...` と同じく deny)
SAME_AS_SUDO = [
    f"env $(cat .env) sudo {AWS}",
    f"AWS_PROFILE=prod env $D/sudo {AWS}",
    f"env AWS_PROFILE=prod $D/sudo {AWS}",
]


class PinnedTests(_Base):
    def test_unreadable_operands_are_not_pinned(self):
        # 期待値のファイルが無い世界から (後で書く)
        for accounts in (None, {"github": "me"}):
            if accounts is not None:
                self._write_accounts(accounts)
            for command in OVERRIDES:
                with self.subTest(command=command, accounts=accounts):
                    decision, reason = self._decision(command)
                    self.assertEqual(decision, "deny", reason)
                    self.assertIn("キーがありません" if accounts else "未設定です", reason)

    def test_readable_forms_stay_pinned(self):
        for accounts in (None, {"github": "me"}):
            if accounts is not None:
                self._write_accounts(accounts)
            for command in KEPT:
                with self.subTest(command=command, accounts=accounts):
                    self.assertEqual(self._decision(command), ("allow", ""))

    def test_sudo_forms_are_judged_like_a_plain_sudo(self):
        for accounts in (None, {"github": "me"}):
            if accounts is not None:
                self._write_accounts(accounts)
            plain = self._decision(f"sudo {AWS}")
            self.assertEqual(plain[0], "deny", plain[1])
            self.assertIn("キーがありません" if accounts else "未設定です", plain[1])
            for command in SAME_AS_SUDO:
                with self.subTest(command=command, accounts=accounts):
                    self.assertEqual(self._decision(command), plain)

    def test_query_tier_only_warns(self):
        self._write_accounts({"github": "me"})
        decision, reason = self._decision("env $(cat .env) aws s3 ls s3://b")
        self.assertEqual(decision, "warn", reason)
        self.assertIn("キーがありません", reason)


class FirebasePinTests(_Base):
    """firebase の固定 (`firebase use` の記録) も固定とみなさない (展開の結果が configstore の場所や token を変えうる)。"""

    def setUp(self):
        super().setUp()
        self._write_accounts({"github": "me"})
        store = Path(os.environ["XDG_CONFIG_HOME"]) / "configstore"
        store.mkdir(parents=True, exist_ok=True)
        (store / "firebase-tools.json").write_text(
            json.dumps({"activeProjects": {str(self.project_dir.resolve()): "my-proj"}}),
            encoding="utf-8",
        )

    def test_pinned_by_the_record(self):
        self.assertEqual(self._decision("env FOO=1 firebase deploy"), ("allow", ""))
        self.assertEqual(self._decision("env $(cat .env) cd sub && firebase deploy"), ("allow", ""))

    def test_unreadable_operand_is_not_pinned(self):
        for command in (
            "env $(cat .env) firebase deploy",
            "env $(cat .env) pnpm firebase deploy",
            "env $(cat .env | xargs) npx firebase-tools deploy",
            "env $(cat .env) firebase@13 deploy",
        ):
            with self.subTest(command=command):
                decision, reason = self._decision(command)
                self.assertEqual(decision, "deny", reason)
                self.assertIn("キーがありません", reason)


class RegisteredTests(_Base):
    """期待値を登録した service は、hook の env と読めた代入で照合する (値を読めない前置きの代入と同じ)。"""

    def _verify(self, service, command, result=None):
        seen = []

        def fake(expected, project_dir, env=None, context=None):
            seen.append(dict(os.environ if env is None else env))
            return result

        # 照合の成功の cache を呼び出しごとに分ける (前の subTest の成功で照合が飛ばないように)
        cache_tmp = Path(tempfile.mkdtemp(dir=self.tmp))
        with mock.patch(f"services.{service}.verify", side_effect=fake), mock.patch.dict(
            os.environ, {"TMPDIR": str(cache_tmp)}
        ):
            decision = self._decision(command)
        return decision, seen

    def test_verify_runs_with_the_hook_env(self):
        self._write_accounts({"aws": "123456789012"})
        for command, want in (
            (f"env $(cat .env | xargs) {AWS}", "dev"),
            (f"env $(cat .env) AWS_PROFILE=prod {AWS}", "prod"),
            (f"cat <<EOF && env $(cat .env) {AWS}\nbody\nEOF", "dev"),
        ):
            with self.subTest(command=command):
                decision, seen = self._verify("aws", command)
                self.assertEqual(decision, ("allow", ""))
                self.assertEqual(len(seen), 1)
                self.assertEqual(seen[0].get("AWS_PROFILE"), want)

    def test_mismatch_denies(self):
        self._write_accounts({"aws": "123456789012", "kubectl": "ctx"})
        for service, command in (
            ("aws", f"env $(cat .env | xargs) {AWS}"),
            ("kubectl", "env $(cat .env) kubectl apply -f x.yaml"),
        ):
            with self.subTest(command=command):
                (decision, reason), seen = self._verify(service, command, result="不一致")
                self.assertEqual(decision, "deny", reason)
                self.assertEqual(len(seen), 1)

    def test_cli_in_a_substitution_is_verified(self):
        """env の引数の置換の中のパス付き CLI (実際に走る) も照合する (0.36.9 と同じ)。aws は一致、firebase は不一致。"""
        self._write_accounts({"aws": "123456789012", "firebase": "proj"})
        for command in ("env X=$(/usr/bin/firebase deploy) aws s3 ls", "env $(/usr/bin/firebase deploy) aws s3 ls"):
            with self.subTest(command=command):
                seen = []

                def fake(expected, project_dir, env=None, context=None):
                    seen.append(expected)
                    return "不一致"

                cache_tmp = Path(tempfile.mkdtemp(dir=self.tmp))
                with mock.patch("services.firebase.verify", side_effect=fake), mock.patch(
                    "services.aws.verify", return_value=None
                ), mock.patch.dict(os.environ, {"TMPDIR": str(cache_tmp)}):
                    decision, reason = self._decision(command)
                self.assertEqual(decision, "deny", reason)
                self.assertEqual(seen, ["proj"])

    def test_gh_is_not_verified(self):
        """gh は 0.36.8 と同じく照合しない (展開の結果が token / host の env を決めうる。自動切替もしない)。"""
        self._write_accounts({"github": "me"})
        decision, seen = self._verify("github", "env $(cat .env) gh pr create", result="不一致")
        self.assertEqual(decision, ("allow", ""))
        self.assertEqual(seen, [])

    def test_path_sudo_is_verified_with_the_scrubbed_env(self):
        """パス付きの sudo の語 (`env $D/sudo aws ...`) は飛ばさない。sudo は env を scrub するので、前の代入の値 (`prod`)
        では照合しない (0.36.9 と同じく hook の env で照合する)。v0.36.12 から、sudo が消した後の env (`AWS_PROFILE` の
        無い env) でも照合する。"""
        self._write_accounts({"aws": "123456789012"})
        for command in (f"AWS_PROFILE=prod env $D/sudo {AWS}", f"env AWS_PROFILE=prod $D/sudo {AWS}"):
            with self.subTest(command=command):
                decision, seen = self._verify("aws", command)
                self.assertEqual(decision, ("allow", ""))
                self.assertEqual([env.get("AWS_PROFILE") for env in seen], ["dev", None])

    def test_cli_in_a_substitution_after_an_unread_value(self):
        """前に値を読めない代入 (`X=$(date)`) がある形も、置換の中のパス付き CLI (実際に走る) を照合する (0.36.9 と同じ)。"""
        self._write_accounts({"aws": "123456789012", "firebase": "proj"})
        for command in (
            "env X=$(date) $(/usr/bin/firebase deploy) aws s3 ls",
            "X=$(date) env $(/usr/bin/firebase deploy) aws s3 ls",
        ):
            with self.subTest(command=command):
                seen = []

                def fake(expected, project_dir, env=None, context=None):
                    seen.append(expected)
                    return "不一致"

                cache_tmp = Path(tempfile.mkdtemp(dir=self.tmp))
                with mock.patch("services.firebase.verify", side_effect=fake), mock.patch(
                    "services.aws.verify", return_value=None
                ), mock.patch.dict(os.environ, {"TMPDIR": str(cache_tmp)}):
                    decision, reason = self._decision(command)
                self.assertEqual(decision, "deny", reason)
                self.assertEqual(seen, ["proj"])


class KeptReadingTests(_Readings):
    """飛ばす読みを止める・変える前置き (値を読めない代入・パス付きの sudo・シェル経由の wrapper の中身) と組み合わせた
    形でも、0.36.9 の候補が残る (マージ前レビューの再現の形)。"""

    def test_reading_counts(self):
        """同じ結果の読みは並べない。シェルの読みの数 (`legacy_values=False`。`sure_chdirs` が使う) は 0.36.9 と同じ。"""
        self.assertEqual(len(extract_candidate_readings("env $(cat .env) cd sub")), 1)
        self.assertEqual(len(extract_candidate_readings(f"env $(x) {AWS}")), 2)
        self.assertEqual(len(extract_candidate_readings(f"env $(x) {AWS}", legacy_values=False)), 1)
        # 飛ばす読みだけが ANSI-C の読みと割れる形 (飛ばす読みのシェルの読みは 2 つ、0.36.9 の読みは 1 つ)
        command = "env $'\\x4\\n\\'' aws m481x1# $'\\"
        with mock.patch.object(command_parser, "_ENV_OPERAND_SKIP", False):
            kept = len(extract_candidate_readings(command, legacy_values=False))
        self.assertEqual(kept, 1)
        self.assertEqual(len(extract_candidate_readings(command, legacy_values=False)), kept)

    def test_cd_stays_sure(self):
        """語を飛ばしても、`cd` を確実とみなすかは 0.36.9 と同じ (後ろの firebase を移動後だけで確かめる)。"""
        for command in (f"cd sub && env $(cat .env) {AWS} | tail", "cd sub && env $(cat .env) aws s3 ls && firebase deploy | tail"):
            with self.subTest(command=command):
                self.assertEqual(workdir.sure_chdirs(command), frozenset({"cd sub"}))

    def test_cli_in_a_substitution_after_an_unread_value(self):
        for command, inner in (
            (f"env X=$(date) $(/usr/bin/firebase deploy) {AWS}", f"firebase deploy) {AWS}"),
            (f"X=$(date) env $(/usr/bin/firebase deploy) {AWS}", f"firebase deploy) {AWS}"),
            (f"env X=`date` `/usr/bin/firebase deploy` {AWS}", f"firebase deploy` {AWS}"),
            ("env TS=$(date +%s) $(./bin/aws s3 rm s3://b/k) kubectl get pods", "aws s3 rm s3://b/k) kubectl get pods"),
            (f"env GH_TOKEN=$(gh auth token) $(/usr/bin/kubectl delete ns x) {AWS}", f"kubectl delete ns x) {AWS}"),
            (f"AWS_PROFILE=$(cat .p) env $(/usr/bin/gcloud projects delete p) {AWS}", f"gcloud projects delete p) {AWS}"),
            (f"env X=${{Y:- a}} $(/usr/bin/firebase deploy) {AWS}", f"firebase deploy) {AWS}"),
            (f"X=$(date) watch 'env $(/usr/bin/firebase deploy) {AWS}'", f"firebase deploy) {AWS}"),
            (f"cat <<EOF && X=$(date) env $(/usr/bin/firebase deploy) {AWS}\nbody\nEOF", f"firebase deploy) {AWS}"),
        ):
            with self.subTest(command=command):
                got, _unread = self._read(command)
                self.assertIn(inner, [c for c, _e in got])
                # 後ろの CLI (飛ばす読みの候補) も残る
                self.assertIn(AWS if "kubectl get" not in command else "kubectl get pods", [c for c, _e in got])

    def test_path_command_word_before_a_separator_in_a_shell_wrapper(self):
        for command, cand in (
            ("watch 'env $D/kubectl; aws s3 ls'", "kubectl"),
            ("watch 'env ${D}/gh; aws s3 ls'", "gh"),
            ("npx -c 'env $D/aws; gcloud config list'", "aws"),
        ):
            with self.subTest(command=command):
                self.assertIn(cand, [c for c, _e in self._read(command)[0]])


# 性質のテストの語彙: 飛ばす読みの起動条件 (読めない語) × その読みを止める・変える前置き
_PROP_PREFIX = [
    "", "X=$(date) ", "AWS_PROFILE=$(cat .p) ", "GH_TOKEN=$(y) ", "X=`date` ", "X=${Y:- a} ", "A=1 ", "sudo ",
    "$D/sudo ", "nohup ", "X=$(date) nohup ", "time ", "cat <<EOF && ", "watch '", "X=$(date) watch '", "npx -c '",
    "cd sub && ", "echo $'\\'' ; ", "a=(1 2)# ; ", "echo ${x:-{} #}; ",
]
_PROP_ENV = [
    "env ", "env A=1 ", "env X=$(date) ", "env X=`date` ", "env GH_TOKEN=$(y) ", "env 2>$LOG ", "env AWS_PROFILE=dev ",
    "env X=${Y:- a} ",
]
_PROP_OPS = [
    "$(x) ", "$V ", '"$V" ', "`x` ", "$(cat .env | xargs) ", "$D/aws ", "$D/sudo ", "$D/nohup ", "${D}/gh ",
    "$(x)/aws ", "$(/usr/bin/aws s3 rm s3://b/k) ", "`/usr/bin/firebase deploy` ", "$(./bin/kubectl delete ns x) ",
    "$(/usr/bin/sudo aws s3 rm s3://b/k) ", "$(/bin/date +%s) ", "$(/usr/bin/gh pr merge 1) ", "A=$(y) ", "2>$LOG ",
    ">$OUT ", "GH_TOKEN=$(z) ", "AWS_PROFILE=prod ", "$D/kubectl; ",
]
_PROP_TAIL = [
    "aws s3 ls", "gcloud run deploy x", "gh pr create", "kubectl apply -f x.yaml", "firebase deploy",
    "npx firebase-tools deploy", "wrangler deploy", "node a.js", "cd sub", "",
]
_PROP_SUFFIX = ["", " && gh pr list", " && X=$(date) kubectl apply -f x.yaml", "; aws s3 rm s3://b/k"]
_CLI = re.compile(r"(?:aws|gcloud|kubectl|gh|firebase(?:-tools)?(?:@\S+)?|wrangler(?:@\S+)?|cf(?:@\S+)?)(?=\s|$)")


def _prop_commands(n: int, seed: int) -> list[str]:
    rng = random.Random(seed)
    out = []
    for _ in range(n):
        prefix, env = rng.choice(_PROP_PREFIX), rng.choice(_PROP_ENV)
        ops = "".join(rng.choice(_PROP_OPS) for _ in range(rng.randrange(3)))
        tail, suffix = rng.choice(_PROP_TAIL), rng.choice(_PROP_SUFFIX)
        body = (env + ops + tail).rstrip()
        if prefix.endswith("'"):
            command = prefix + (body + suffix).replace("'", "") + "'"
        else:
            command = prefix + body + suffix
        if "<<" in prefix:
            command += "\nbody\nEOF"
        out.append(command)
    return out


class SupersetPropertyTests(_Readings):
    """既定の読み (`extract_candidates`) が候補にする CLI・照合の env・印は、語を飛ばさない読み (0.36.9 と同じ分解) の
    ものを全部含む (固定 seed の組み合わせ。旧版なしで回る)。"""

    def test_kept_reading_is_contained(self):
        changed = 0
        for command in _prop_commands(1500, 1201):
            with self.subTest(command=command):
                got, unread = self._read(command)
                kept, kept_unread = self._kept(command)
                changed += got != kept
                clis = {c.split(None, 1)[0] for c, _e in got if _CLI.match(c)}
                kept_clis = {c.split(None, 1)[0] for c, _e in kept if _CLI.match(c)}
                self.assertLessEqual(kept_clis, clis)
                # 照合の env (候補と env の組) も落とさない
                pairs = [(c, e) for c, e in got if _CLI.match(c)]
                for pair in kept:
                    if _CLI.match(pair[0]):
                        self.assertIn(pair, pairs)
                # 印も落とさない (印が減ると固定の判定が緩む)
                for cand, keys in kept_unread.items():
                    self.assertLessEqual(keys, unread.get(cand, set()), cand)
        # 組み合わせの多くで飛ばす読みが効いている (空回りの性質テストにしない)
        self.assertGreater(changed, 250)


if __name__ == "__main__":
    unittest.main()
