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
- 代入の形の語 (`env X=$(/usr/bin/firebase deploy) aws ...`)・語の頭のリダイレクト (`env FOO=1 2>$LOG aws ...`)・
  basename が CLI の名前になる語 (`env $D/aws gcloud ...`) は飛ばさない (0.36.9 と同じ候補と判定)。置換の中の
  パス付き CLI の語 (`env $(/usr/bin/firebase deploy) aws ...`) は、置換の中の CLI と後ろの CLI の両方を候補にする
"""
from __future__ import annotations

import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import _testutil  # noqa: F401

from core import workdir  # noqa: E402
from core.command_parser import (  # noqa: E402
    UNKNOWN_ENV,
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


class UnreadableOperandTests(_Readings):
    def test_marker_is_the_workdir_any_env(self):
        self.assertEqual(UNKNOWN_ENV, ANY)

    def test_each_unreadable_operand(self):
        for operand in UNREADABLE:
            command = f"env {operand} {AWS}"
            with self.subTest(command=command):
                self.assertEqual(self._read(command), ([(AWS, {})], {AWS: {ANY}}))

    def test_each_cli_name(self):
        """飛ばした後ろが CLI の名前 (gh を除く) なら候補にする。"""
        for cli in (
            "aws s3 rm s3://b/k", "gcloud run deploy x", "firebase deploy", "kubectl apply -f x.yaml",
            "wrangler deploy", "cf push",
        ):
            command = f"env $(cat .env | xargs) {cli}"
            with self.subTest(command=command):
                self.assertEqual(self._read(command), ([(cli, {})], {cli: {ANY}}))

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
                self.assertEqual(self._read(command), ([(AWS, want_env)], {AWS: {ANY}}))

    def test_many_operands_in_one_round(self):
        """読めない語と代入の並びは 1 回の剥がしで全部飛ばす (語ごとに剥がしの回数 (上限 8) を使わない)。"""
        many = " ".join(f"$({c})" for c in "abcdefghij")
        self.assertEqual(self._read(f"env {many} {AWS}"), ([(AWS, {})], {AWS: {ANY}}))
        mixed = "$(a) FOO=1 $(b) $(c) FOO=2 " + " ".join(f"$({c})" for c in "defghij")
        self.assertEqual(self._read(f"env {mixed} {AWS}"), ([(AWS, {"FOO": "2"})], {AWS: {ANY}}))

    def test_unreadable_assignment_after_the_operand_keeps_its_own_mark(self):
        self.assertEqual(
            self._read(f"env $(x) X=$(cat f) {AWS}"), ([(AWS, {})], {AWS: {ANY, "X"}})
        )
        # 置換の中のパス付きコマンドの値は 0.29.9 の読みも足す (`_LEGACY_VALUE_SEEN`)。その読みは代入の語で止まり (代入の
        # 形の語は飛ばさない)、置換の中の firebase (実際に走る) を 0.29.9 と同じく候補にする
        fb = f"firebase deploy) {AWS}"
        self.assertEqual(
            self._read(f"env $(x) X=$(/usr/bin/firebase deploy) {AWS}"),
            ([(AWS, {}), (fb, {})], {AWS: {ANY, "X"}, fb: {ANY}}),
        )

    def test_path_command_in_a_substitution_operand(self):
        """置換の中のパス付きコマンドの語 (`$(/usr/bin/firebase deploy)`) は、既定の読みで飛ばして後ろの CLI を候補にし、
        0.29.9 の読みで置換の中の CLI も候補に残す (実際のシェルではどちらも走る。0.36.9 は置換の中の CLI だけを
        basename で候補にしていた)。"""
        for operand, inner in (
            ("$(/usr/bin/firebase deploy)", "firebase deploy)"),
            ("`/usr/bin/firebase deploy`", "firebase deploy`"),
            ("$(./bin/firebase deploy)", "firebase deploy)"),
            ("$(/usr/bin/gh pr create)", "gh pr create)"),
        ):
            command = f"env {operand} {AWS}"
            with self.subTest(command=command):
                self.assertEqual(self._read(command), ([(AWS, {}), (f"{inner} {AWS}", {})], {AWS: {ANY}}))
        # 前に読めない語があれば、置換の中の CLI の候補にも印が付く (前の語の展開の結果が env の引数になる)
        fb = f"firebase deploy) {AWS}"
        self.assertEqual(
            self._read(f"env $(x) $(/usr/bin/firebase deploy) {AWS}"),
            ([(AWS, {}), (fb, {})], {AWS: {ANY}, fb: {ANY}}),
        )

    def test_command_word_with_a_path_after_the_operand(self):
        """0.36.9 の読みが basename で CLI と読む語 (`$D/aws`) は env が起動するコマンドの語で、飛ばさない (後ろの
        `gcloud` は aws の引数)。"""
        cand = "aws gcloud run deploy x"
        self.assertEqual(self._read("env $(x) $D/aws gcloud run deploy x"), ([(cand, {})], {cand: {ANY}}))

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
                self.assertEqual(self._read(command), ([(cand, {})], {cand: {ANY}}))

    def test_gh_token_after_the_operand_keeps_the_line_reading(self):
        """飛ばした語の後ろの gh の token / host の代入 (効くのは gh 以外の CLI) で、heredoc の行を 0.29.9 の読みに回さない
        (同じ行の `X=$(date) kubectl ...` の kubectl を候補に残す)。"""
        k = "kubectl apply -f x.yaml"
        for first, cand in (
            ("env $(x) GH_TOKEN=$(y) wrangler deploy", "wrangler deploy"),
            ("env $(x) GH_TOKEN=$T aws s3 cp c s3://b/k", "aws s3 cp c s3://b/k"),
            ("env $(x) GH_HOST=$(h) gcloud run deploy x", "gcloud run deploy x"),
        ):
            command = f"cat <<EOF && {first} && gh pr create && X=$(date) {k}\nbody\nEOF"
            with self.subTest(command=command):
                got, unread = self._read(command)
                self.assertEqual([c for c, _e in got], ["cat", cand, "gh pr create", k])
                self.assertEqual(unread.get(k), {"X"})

    def test_self_reference_after_the_operand_is_read_as_the_hook_env(self):
        """飛ばした語の後ろの自己参照の代入は、前置きの代入と同じく hook の env の値のままと読む (v0.36.5 の読み)。"""
        with mock.patch.dict(os.environ, {"AWS_PROFILE": "dev"}):
            self.assertEqual(
                self._read(f"env $(x) AWS_PROFILE=$AWS_PROFILE {AWS}"), ([(AWS, {})], {AWS: {ANY}})
            )

    def test_later_segments_are_read_as_before(self):
        """前のセグメントで飛ばした印を、後ろのセグメントに持ち越さない (後ろの heredoc の行の `cat` を、飛ばした
        env が起動する段と読んで読み直すと、その行の aws が消える)。"""
        self.assertEqual(
            self._read(f"env $(x) {AWS}; X=$(date) gh pr create"),
            ([(AWS, {}), ("gh pr create", {})], {AWS: {ANY}, "gh pr create": {"X"}}),
        )
        k2 = "aws s3 rm s3://b/k2"
        self.assertEqual(
            self._read(f"env $(x) {AWS}; cat <<EOF && env $(y) {k2}\nbody\nEOF"),
            ([(AWS, {}), ("cat", {}), (k2, {})], {AWS: {ANY}, k2: {ANY}}),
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
                self.assertEqual(self._read(command), ([(cand, {})], {cand: {ANY}}))

    def test_sudo_after_the_operand_scrubs_the_mark(self):
        """env を scrub する sudo の後ろの CLI には、展開した値が届かない (前置きの代入と同じ)。"""
        self.assertEqual(self._read(f"env $(cat .env) sudo {AWS}"), ([(AWS, {})], {}))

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
                self.assertEqual(self._read(command), ([(AWS, {})], {AWS: {ANY}}))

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
                self.assertEqual([c for c, _e in got], cands)
                self.assertEqual(unread, {marked: {ANY}})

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
                self.assertEqual(unread, want)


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
        # 0.36.9 の読みが basename で CLI と読む語 (env が起動するコマンドの語。後ろの gcloud は aws の引数)
        ("env $D/aws gcloud run deploy x", [("aws gcloud run deploy x", {})], {}),
        ("env $HOME/bin/gh pr create", [("gh pr create", {})], {}),
        ("env $D/gh aws s3 ls", [("gh aws s3 ls", {})], {}),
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
        got, unread = self._read(f"cat <<EOF && env $(x) {AWS} && gh pr create\nbody\nEOF")
        self.assertEqual([c for c, _e in got], ["cat", AWS, "gh pr create"])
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
    f"env $(cat .env) sudo {AWS}",
    "env FOO=bar gcloud run deploy x",
    # 名前を読める代入の値の置換・語の頭のリダイレクト・パス付きのコマンドの語 (aws は起動時の値で走る。実測)
    f"env X=$(/bin/date +%s) {AWS}",
    f"env FOO=1 2>$LOG {AWS}",
    f'env FOO=1 >"$OUT" {AWS}',
    f'env FOO=1 <<<"$x" {AWS}',
    f"env FOO=1 &>$L {AWS}",
    f"env $D/{AWS}",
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


if __name__ == "__main__":
    unittest.main()
