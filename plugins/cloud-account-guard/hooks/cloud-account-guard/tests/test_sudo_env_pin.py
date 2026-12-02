"""v0.36.11: env を消す sudo の後ろの CLI は、起動時の env の固定で通さない。

期待値が未登録の aws / gcloud / firebase は、ディレクトリ単位の固定 (aws / gcloud の環境変数、firebase の
`firebase use` の記録) があれば照合せずに通す (v0.19.0)。0.36.10 までは、その固定を hook の env だけで確かめ、
`sudo aws s3 rm ...` を `AWS_PROFILE` の固定で通していた。sudo は `-E` / `--preserve-env` が無いと env を消す
(sudoers の env_reset) ので、aws は `AWS_PROFILE` の無い env で走る。0.36.11 は、sudo の後ろの候補が見る env
(`command_parser.sudo_env_candidates`) でも固定を確かめ、hook の env と両方で固定されているときだけ固定とみなす。

`MEASURED` は、env_reset を模した偽の sudo (PATH と HOME だけを残し、`--preserve-env=LIST` の名前と sudo の引数の
`NAME=value` を足す。`-E` / `--preserve-env` は env をそのまま残す。sudo 自体は起動しない) を PATH の先頭に置いて、
bash 3.2 (`/bin/bash`) と `zsh -f` に流したときに、偽の CLI が見た固定の変数の値 (CLI の呼び出しごと。aws は
`AWS_PROFILE`、gcloud は `CLOUDSDK_CORE_ACCOUNT`、firebase は `XDG_CONFIG_HOME` (記録を探す場所)。None は変数が
無い)。起動時の env は `AWS_PROFILE=prod` / `CLOUDSDK_CORE_ACCOUNT=a@example.com` / `XDG_CONFIG_HOME=<起動時>`。
どの形も 2 つのシェルで同じ値だった。固定 (allow) が正しいのは、どの呼び出しも起動時の固定の値を見るときちょうど。
"""
from __future__ import annotations

import json
import os
import random
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import _testutil  # noqa: F401

from core import command_parser, dispatcher  # noqa: E402
from core.command_parser import _sudo_kept_env, extract_candidates, sudo_env_candidates  # noqa: E402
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
# 値を読めなかった代入の印 (v0.36.12。直す前の版で属性が無くても、記録の比較の FAIL として数える)
UNREAD = getattr(command_parser, "SUDO_UNREAD_VALUE", "\0")
GCLOUD = "gcloud run deploy x"
FIREBASE = "firebase deploy"
LAUNCH = "<launch>"
# 起動時の固定の値 (CLI ごと。`MEASURED` の値と比べる)
PINNED = {"aws": "prod", "gcloud": "a@example.com", "firebase": LAUNCH}

# 形 → 呼ばれた CLI ごとの (CLI, 見た値)。生成: 上の偽の sudo と偽の CLI での実測 (bash 3.2 / zsh -f で同じ値)
MEASURED = {
    'sudo aws s3 rm s3://b/k': (('aws', None),),
    'sudo -u root aws s3 rm s3://b/k': (('aws', None),),
    'sudo -n aws s3 rm s3://b/k': (('aws', None),),
    'sudo -uE aws s3 rm s3://b/k': (('aws', None),),
    'sudo -- aws s3 rm s3://b/k': (('aws', None),),
    'sudo -H aws s3 rm s3://b/k': (('aws', None),),
    "sudo watch 'aws s3 rm s3://b/k'": (('aws', None),),
    "sudo watch 'true && aws s3 rm s3://b/k'": (('aws', None),),
    "sudo npx -c 'aws s3 rm s3://b/k'": (('aws', None),),
    "watch 'sudo aws s3 rm s3://b/k'": (('aws', None),),
    "watch 'sudo aws s3 rm s3://b/k && aws s3 ls'": (('aws', None), ('aws', 'prod'),),
    "sudo -s 'aws s3 rm s3://b/k'": (('aws', None),),
    'sudo nohup aws s3 rm s3://b/k': (('aws', None),),
    'nohup sudo aws s3 rm s3://b/k': (('aws', None),),
    'sudo env aws s3 rm s3://b/k': (('aws', None),),
    'sudo timeout 5 aws s3 rm s3://b/k': (('aws', None),),
    '$D/sudo aws s3 rm s3://b/k': (('aws', None),),
    '\\sudo aws s3 rm s3://b/k': (('aws', None),),
    'env $D/sudo aws s3 rm s3://b/k': (('aws', None),),
    'env $(cat .env) sudo aws s3 rm s3://b/k': (('aws', None),),
    'X=$(date) sudo aws s3 rm s3://b/k': (('aws', None),),
    'AWS_PROFILE=prod sudo aws s3 rm s3://b/k': (('aws', None),),
    'AWS_PROFILE=$AWS_PROFILE sudo aws s3 rm s3://b/k': (('aws', None),),
    'sudo --preserve-env=OTHER aws s3 rm s3://b/k': (('aws', None),),
    'AWS_PROFILE=$AWS_PROFILE sudo --preserve-env=OTHER aws s3 rm s3://b/k': (('aws', None),),
    'AWS_PROFILE=prod sudo --preserve-env=OTHER aws s3 rm s3://b/k': (('aws', None),),
    'sudo --preserve-env= aws s3 rm s3://b/k': (('aws', None),),
    'sudo sudo -E aws s3 rm s3://b/k': (('aws', None),),
    'sudo -E sudo aws s3 rm s3://b/k': (('aws', None),),
    "sudo watch 'sudo --preserve-env=AWS_PROFILE aws s3 rm s3://b/k'": (('aws', None),),
    "sudo watch 'AWS_PROFILE=prod true && aws s3 rm s3://b/k'": (('aws', None),),
    'sudo AWS_PROFILE=prod sudo aws s3 rm s3://b/k': (('aws', None),),
    'sudo cat <<EOF && sudo aws s3 rm s3://b/k\nx\nEOF': (('aws', None),),
    'su\\\ndo aws s3 rm s3://b/k': (('aws', None),),
    'sudo gcloud run deploy x': (('gcloud', None),),
    'sudo --preserve-env=OTHER gcloud run deploy x': (('gcloud', None),),
    'sudo firebase deploy': (('firebase', None),),
    'sudo -u root firebase deploy': (('firebase', None),),
    'sudo -E aws s3 rm s3://b/k': (('aws', 'prod'),),
    'sudo -nE aws s3 rm s3://b/k': (('aws', 'prod'),),
    'sudo -En aws s3 rm s3://b/k': (('aws', 'prod'),),
    'sudo -u root -E aws s3 rm s3://b/k': (('aws', 'prod'),),
    'sudo --preserve-env aws s3 rm s3://b/k': (('aws', 'prod'),),
    'sudo --preserve-env=AWS_PROFILE aws s3 rm s3://b/k': (('aws', 'prod'),),
    'sudo --preserve-env=OTHER,AWS_PROFILE aws s3 rm s3://b/k': (('aws', 'prod'),),
    'sudo --preserve-env="AWS_PROFILE" aws s3 rm s3://b/k': (('aws', 'prod'),),
    'sudo --preserve-env=OTHER --preserve-env=AWS_PROFILE aws s3 rm s3://b/k': (('aws', 'prod'),),
    'AWS_PROFILE=prod sudo --preserve-env=AWS_PROFILE aws s3 rm s3://b/k': (('aws', 'prod'),),
    'sudo AWS_PROFILE=prod aws s3 rm s3://b/k': (('aws', 'prod'),),
    'sudo AWS_PROFILE=$AWS_PROFILE aws s3 rm s3://b/k': (('aws', 'prod'),),
    'sudo AWS_PROFILE=${AWS_PROFILE:-x} aws s3 rm s3://b/k': (('aws', 'prod'),),
    'sudo env AWS_PROFILE=prod aws s3 rm s3://b/k': (('aws', 'prod'),),
    "sudo AWS_PROFILE=prod watch 'true && aws s3 rm s3://b/k'": (('aws', 'prod'),),
    "sudo watch 'true && AWS_PROFILE=prod aws s3 rm s3://b/k'": (('aws', 'prod'),),
    "AWS_PROFILE=prod watch 'sudo --preserve-env=AWS_PROFILE aws s3 rm s3://b/k'": (('aws', 'prod'),),
    'sudo AWS_PROFILE=prod sudo --preserve-env=AWS_PROFILE aws s3 rm s3://b/k': (('aws', 'prod'),),
    'sudo cat <<EOF && aws s3 rm s3://b/k\nx\nEOF': (('aws', 'prod'),),
    "watch 'sudo true && aws s3 rm s3://b/k'": (('aws', 'prod'),),
    'sudo -E gcloud run deploy x': (('gcloud', 'a@example.com'),),
    'sudo CLOUDSDK_CORE_ACCOUNT=a@example.com gcloud run deploy x': (('gcloud', 'a@example.com'),),
    'sudo --preserve-env=CLOUDSDK_CORE_ACCOUNT gcloud run deploy x': (('gcloud', 'a@example.com'),),
    'sudo -E firebase deploy': (('firebase', LAUNCH),),
    'sudo --preserve-env=XDG_CONFIG_HOME firebase deploy': (('firebase', LAUNCH),),
    'sudo XDG_CONFIG_HOME=$XDG_CONFIG_HOME firebase deploy': (('firebase', LAUNCH),),
    'sudo X=1 Y=$($D/firebase deploy)': (('firebase', LAUNCH),),
    'sudo $($D/firebase deploy)': (('firebase', LAUNCH),),
    "sudo --preserve-env=D watch 'X=$($D/firebase deploy) true'": (('firebase', None),),
    'aws s3 rm s3://b/k': (('aws', 'prod'),),
    'env AWS_PROFILE=prod aws s3 rm s3://b/k': (('aws', 'prod'),),
    'nohup aws s3 rm s3://b/k': (('aws', 'prod'),),
    "watch 'aws s3 rm s3://b/k'": (('aws', 'prod'),),
    'gcloud run deploy x': (('gcloud', 'a@example.com'),),
    'firebase deploy': (('firebase', LAUNCH),),
}


class _Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.project_dir = self.tmp / "repo"
        (self.project_dir / ".git").mkdir(parents=True)
        (self.project_dir / "firebase.json").write_text("{}", encoding="utf-8")
        cache_tmp = self.tmp / "cache"
        cache_tmp.mkdir()
        xdg = self.tmp / "xdg"
        store = xdg / "configstore" / "firebase-tools.json"
        store.parent.mkdir(parents=True)
        store.write_text(
            json.dumps({"activeProjects": {os.path.realpath(self.project_dir): "my-proj"}}), encoding="utf-8"
        )
        patcher = mock.patch.dict(
            os.environ,
            {
                "CLAUDE_PROJECT_DIR": str(self.project_dir),
                "TMPDIR": str(cache_tmp),
                "AWS_PROFILE": "prod",
                "CLOUDSDK_CORE_ACCOUNT": "a@example.com",
                "XDG_CONFIG_HOME": str(xdg),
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


class MeasuredPinTests(_Base):
    """固定の判定が、実シェルの sudo の下の CLI が見る値と一致する (期待値ファイルの無い世界と、未登録の世界)。"""

    def test_the_table_has_both_sides(self):
        pinned = [form for form, calls in MEASURED.items() if all(v == PINNED[cli] for cli, v in calls)]
        self.assertGreaterEqual(len(pinned), 20)
        self.assertGreaterEqual(len(MEASURED) - len(pinned), 30)
        for form, calls in MEASURED.items():
            self.assertTrue(calls, form)

    def test_decision_follows_the_measured_env(self):
        for accounts in (None, {"github": "me"}):
            if accounts is not None:
                self._write_accounts(accounts)
            for form, calls in MEASURED.items():
                runs_pinned = all(value == PINNED[cli] for cli, value in calls)
                with self.subTest(form=form, accounts=accounts):
                    decision, reason = self._decision(form)
                    self.assertEqual(decision, "allow" if runs_pinned else "deny", reason)
                    if not runs_pinned:
                        self.assertIn("キーがありません" if accounts else "未設定です", reason)

    def test_the_cli_of_a_substitution_runs_outside_the_sudo(self):
        """置換の中のパス付きの CLI (0.29.9 / 0.36.7 の読みの候補) は、この行を読むシェルが sudo の前に走らせる。"""
        for accounts in (None, {"github": "me"}):
            if accounts is not None:
                self._write_accounts(accounts)
            for form in (
                "sudo X=1 Y=$(/usr/bin/firebase deploy)",
                "sudo $(/usr/bin/firebase deploy)",
                "sudo X=`/usr/bin/firebase deploy`",
            ):
                with self.subTest(form=form, accounts=accounts):
                    self.assertEqual(self._decision(form), ("allow", ""))
            # 中身を走らせるシェルが sudo の後ろなら、置換の CLI も sudo の後ろ
            form = "sudo watch 'X=$(/usr/bin/firebase deploy) true'"
            with self.subTest(form=form, accounts=accounts):
                self.assertEqual(self._decision(form)[0], "deny")

    def test_query_tier_only_warns(self):
        self._write_accounts({"github": "me"})
        decision, reason = self._decision("sudo aws s3 ls s3://b")
        self.assertEqual(decision, "warn", reason)
        self.assertIn("キーがありません", reason)


def _records(command):
    """`sudo_env_candidates` の結果を {候補: {(残す名前の sorted tuple, 代入の並び)}} にする。"""
    try:
        found = sudo_env_candidates(command)
        return {cand: {(tuple(sorted(kept)), values) for kept, values in recs} for cand, recs in found.items()}
    except Exception as e:  # noqa: BLE001
        raise AssertionError(f"例外: {e!r}") from e


class SudoEnvRecordTests(unittest.TestCase):
    """候補が見る env の記録 (残す起動時の env の名前, CLI に届く代入の値)。"""

    def setUp(self):
        patcher = mock.patch.dict(os.environ, {"AWS_PROFILE": "prod"})
        patcher.start()
        self.addCleanup(patcher.stop)

    def _assert_records(self, command, expected):
        try:
            got = _records(command)
        except AssertionError as e:
            self.fail(str(e))
        self.assertEqual(got, expected, command)

    def test_records(self):
        cases = [
            (f"sudo {AWS}", {AWS: {((), ())}}),
            (f"sudo AWS_PROFILE=dev {AWS}", {AWS: {((), (("AWS_PROFILE", "dev"),))}}),
            # sudo の前の代入は、LIST の名前だけ残る
            (f"AWS_PROFILE=dev X=1 sudo --preserve-env=X,AWS_PROFILE {AWS}",
             {AWS: {(("AWS_PROFILE", "X"), (("AWS_PROFILE", "dev"), ("X", "1")))}}),
            (f"AWS_PROFILE=dev X=1 sudo --preserve-env=X {AWS}", {AWS: {(("X",), (("X", "1"),))}}),
            (f"sudo --preserve-env=A --preserve-env=B {AWS}", {AWS: {(("A", "B"), ())}}),
            # 2 つの sudo は、残す名前の共通部分。外側の sudo の引数の代入も、内側の sudo の LIST の外は消える
            (f"sudo --preserve-env=A,B sudo --preserve-env=A {AWS}", {AWS: {(("A",), ())}}),
            (f"sudo AWS_PROFILE=x Y=1 sudo --preserve-env=AWS_PROFILE {AWS}", {AWS: {((), (("AWS_PROFILE", "x"),))}}),
            # 自己参照の sudo の引数は、Bash のシェルが展開した起動時の値
            (f"sudo AWS_PROFILE=$AWS_PROFILE {AWS}", {AWS: {((), (("AWS_PROFILE", "prod"),))}}),
            (f"AWS_PROFILE=$AWS_PROFILE sudo {AWS}", {AWS: {((), ())}}),
            # 代入だけのセグメントは代入の値を残さない (コマンドの呼び出しではない)
            ("sudo AWS_PROFILE=$AWS_PROFILE", {"AWS_PROFILE=$AWS_PROFILE": {((), ())}}),
            ("sudo AWS_PROFILE=$AWS_PROFILE X=1", {"AWS_PROFILE=$AWS_PROFILE X=1": {((), ())}}),
            # シェル経由の wrapper の中身: 2 つ目以降の段は、中身を取り出した時点の記録に段の代入を重ねる
            (f"sudo AWS_PROFILE=x watch 'true && {AWS}'",
             {"true": {((), (("AWS_PROFILE", "x"),))}, AWS: {((), (("AWS_PROFILE", "x"),))}}),
            (f"sudo watch 'AWS_PROFILE=x true && Y=1 {AWS}'",
             {"true": {((), (("AWS_PROFILE", "x"),))}, AWS: {((), (("Y", "1"),))}}),
            (f"sudo watch 'true && sudo --preserve-env=A {AWS}'", {"true": {((), ())}, AWS: {((), ())}}),
            (f"watch 'sudo true && {AWS}'", {"true": {((), ())}}),
            (f"watch 'sudo {AWS} && aws s3 ls'", {AWS: {((), ())}}),
            (f"watch 'sudo watch \"true && {AWS}\"'", {"true": {((), ())}, AWS: {((), ())}}),
            # heredoc の本文を落とした行の、引用符の外の区切りの後ろの段は外のシェルで走る
            (f"sudo cat <<EOF && {AWS}\nx\nEOF", {"cat": {((), ())}}),
            (f"sudo npx -c '{AWS} && aws s3 ls' <<EOF && gcloud run deploy x\nx\nEOF",
             {AWS: {((), ())}, "aws s3 ls": {((), ())}}),
            # 置換の中のパス付きの CLI は、この行を読むシェルが走らせる。値を読めない X は印 (v0.36.12)
            (f"sudo X=$(/usr/bin/firebase deploy) {AWS}", {AWS: {((), (("X", UNREAD),))}}),
            (f"sudo watch 'X=$(/usr/bin/firebase deploy) {AWS}'",
             {AWS: {((), (("X", UNREAD),))}, f"firebase deploy) {AWS}": {((), ())}}),
            # sudo の後ろの、値を読めない代入は印 (v0.36.12。名前も読めない env の引数は UNKNOWN_ENV の印)。sudo の前の
            # 代入は sudo が消すので印も残らない。後ろの静的な代入が勝つ
            (f"sudo AWS_PROFILE=$(cat .p) {AWS}", {AWS: {((), (("AWS_PROFILE", UNREAD),))}}),
            (f"sudo AWS_PROFILE=$P {AWS}", {AWS: {((), (("AWS_PROFILE", UNREAD),))}}),
            # (0.36.9 の読み (env の引数を飛ばさない) の候補 `$(cat .env) aws ...` も並ぶ)
            (f"sudo env $(cat .env) {AWS}", {AWS: {((), (("*", UNREAD),))}, f"$(cat .env) {AWS}": {((), ())}}),
            # 語全体を引用符で包んだ代入は名前を読めるので、UNKNOWN_ENV ではなくその名前の印 (v0.36.13)。名前を読めない語が
            # 1 つでもあれば UNKNOWN_ENV。二重引用符の中で語を分ける展開 (`${arr[@]}` / zsh の `${=x}`) も名前を読めない語
            (f'sudo env "PATH=$PATH" {AWS}', {AWS: {((), (("PATH", UNREAD),))}, f'"PATH=$PATH" {AWS}': {((), ())}}),
            (f"sudo env 'A=$x' {AWS}", {AWS: {((), (("A", UNREAD),))}, f"'A=$x' {AWS}": {((), ())}}),
            (f'sudo env "PATH=$PATH" $V {AWS}', {AWS: {((), (("*", UNREAD),))}, f'"PATH=$PATH" $V {AWS}': {((), ())}}),
            (f'sudo env "A=${{arr[@]}}" {AWS}', {AWS: {((), (("*", UNREAD),))}, f'"A=${{arr[@]}}" {AWS}': {((), ())}}),
            (f'sudo env "A=${{=x}}" {AWS}', {AWS: {((), (("*", UNREAD),))}, f'"A=${{=x}}" {AWS}': {((), ())}}),
            # 後ろの同じ名前の静的な代入が勝ち、自己参照の代入は起動時の値
            (f'sudo env "AWS_PROFILE=$P" AWS_PROFILE=x {AWS}',
             {AWS: {((), (("AWS_PROFILE", "x"),))}, f'"AWS_PROFILE=$P" AWS_PROFILE=x {AWS}': {((), ())}}),
            (f'sudo env "PATH=$PATH" AWS_PROFILE=$AWS_PROFILE {AWS}',
             {AWS: {((), (("AWS_PROFILE", "prod"), ("PATH", UNREAD)))},
              f'"PATH=$PATH" AWS_PROFILE=$AWS_PROFILE {AWS}': {((), ())}}),
            (f"sudo watch 'AWS_PROFILE=$P {AWS}'", {AWS: {((), (("AWS_PROFILE", UNREAD),))}}),
            (f"AWS_PROFILE=$P sudo {AWS}", {AWS: {((), ())}}),
            (f"env $(cat .env) sudo {AWS}", {AWS: {((), ())}}),
            (f"sudo AWS_PROFILE=$P sudo {AWS}", {AWS: {((), ())}}),
            (f"AWS_PROFILE=$P sudo --preserve-env=OTHER {AWS}", {AWS: {(("OTHER",), ())}}),
            (f"AWS_PROFILE=$P sudo --preserve-env=AWS_PROFILE {AWS}",
             {AWS: {(("AWS_PROFILE",), (("AWS_PROFILE", UNREAD),))}}),
            (f"sudo AWS_PROFILE=$P env AWS_PROFILE=dev {AWS}", {AWS: {((), (("AWS_PROFILE", "dev"),))}}),
            (f"sudo AWS_PROFILE=dev env AWS_PROFILE=$P {AWS}", {AWS: {((), (("AWS_PROFILE", UNREAD),))}}),
            # env を保つ sudo だけを通る候補と、sudo の無い候補は記録しない
            (f"sudo -E {AWS}", {}),
            (f"sudo -E sudo -E {AWS}", {}),
            (AWS, {}),
            (f"su\\\ndo {AWS}", {AWS: {((), ())}}),
        ]
        for command, expected in cases:
            with self.subTest(command=command):
                self._assert_records(command, expected)

    def test_kept_env(self):
        cases = [
            ("", ()), ("-n", ()), ("-u root", ()), ("-uE", ()), ("-u -E", ()), ("-- -E", ()),
            ("-E", None), ("-nE", None), ("-En", None), ("-u root -E", None), ("--preserve-env", None),
            ("--preserve-env=A --preserve-env", None),
            ("--preserve-env=A,B", ("A", "B")), ('--preserve-env="A,B"', ("A", "B")),
            ("--preserve-env=A --preserve-env=B", ("A", "B")), ("--preserve-env=", ()),
            ("--preserve-env=$K", ("$K",)), ("--preserve-env=A\\", ()),
        ]
        for flags, expected in cases:
            with self.subTest(flags=flags):
                try:
                    got = _sudo_kept_env(f"{flags} {AWS}")
                except Exception as e:  # noqa: BLE001
                    self.fail(f"例外: {e!r}")
                self.assertEqual(None if got is None else tuple(sorted(got)), expected)

    def test_records_are_on_candidates(self):
        """記録の候補は、分解の候補のどれか。"""
        for command in (f"sudo {AWS}", f"sudo watch 'true && {AWS}'", f"sudo X=$(/usr/bin/firebase deploy) {AWS}"):
            with self.subTest(command=command):
                cands = {cand for cand, _env in extract_candidates(command)}
                self.assertLessEqual(set(_records(command)), cands)


# 締める側だけに働くことを確かめる形 (固定 seed の組み合わせ)
_PREFIXES = ["", "X=$(date) ", "AWS_PROFILE=prod ", "AWS_PROFILE=$AWS_PROFILE ", "$D/", "env $(cat .env) ",
             "nohup ", "cat <<EOF && ", "watch '", "npx -c '", "2>/dev/null ", "env AWS_PROFILE=prod "]
_SUDOS = ["sudo ", "sudo -E ", "sudo -nE ", "sudo -uE ", "sudo -u root ", "sudo --preserve-env ",
          "sudo --preserve-env=AWS_PROFILE ", "sudo --preserve-env=OTHER ", "sudo -s ", "sudo sudo -E ", ""]
_AFTER = ["", "AWS_PROFILE=prod ", "AWS_PROFILE=dev ", "AWS_PROFILE=$AWS_PROFILE ", "X=$(date) ", "env ",
          "watch '", "true && ", "CLOUDSDK_CORE_ACCOUNT=a@example.com ", "XDG_CONFIG_HOME=$XDG_CONFIG_HOME "]
_CLIS = [AWS, "aws s3 ls", GCLOUD, FIREBASE, "gh pr create", "aws --profile prod s3 rm s3://b/k"]
_SUFFIXES = ["", " && aws s3 rm s3://b/j", " | cat", " ; echo done"]


def _form(prefix, sudo, after, cli, suffix):
    quotes = [q for q in (prefix, after) if q.endswith("'")]
    if len(quotes) == 2:
        after = after[:-1] + '"'
        body = prefix + sudo + after + cli + "\"'"
    else:
        body = prefix + sudo + after + cli + ("'" if quotes else "")
    if "<<EOF" in prefix:
        return body + suffix + "\nx\nEOF"
    return body + suffix


class OnlyTightensTests(_Base):
    """記録を足しても、固定とみなす候補は増えず、照合 (verify に渡す service・env・context) は変わらない。"""

    def _run(self, command, verify_log):
        def make(name):
            def fake(expected, project_dir, env=None, context=None):
                verify_log.append((name, sorted((env or {}).items()), sorted((context or {}).items())))
                return "不一致"
            return fake

        patchers = [
            mock.patch(f"services.{name}.verify", side_effect=make(name))
            for name in ("aws", "gcloud", "firebase", "github", "kubectl")
        ]
        for p in patchers:
            p.start()
        try:
            return self._decision(command)[0]
        finally:
            for p in reversed(patchers):
                p.stop()

    def test_records_only_tighten(self):
        rnd = random.Random(36011)
        dims = (_PREFIXES, _SUDOS, _AFTER, _CLIS, _SUFFIXES)
        forms = sorted({_form(*(rnd.choice(d) for d in dims)) for _ in range(500)})
        tightened = 0
        for accounts in ({"github": "me"}, {"aws": "1", "gcloud": "p", "firebase": "x", "github": "me"}):
            self._write_accounts(accounts)
            for form in forms:
                with self.subTest(form=form, accounts=accounts):
                    new_log: list = []
                    new = self._run(form, new_log)
                    old_log: list = []
                    with mock.patch.object(command_parser, "sudo_env_candidates", return_value={}):
                        old = self._run(form, old_log)
                    if old == "deny":
                        self.assertEqual(new, "deny")
                    tightened += old != new
                    self.assertEqual(new_log, old_log)
        # 組み合わせの中に、締まる形がある (比較が空振りしていない)
        self.assertGreater(tightened, 20)


class HookEnvWorldIsKeptTests(_Base):
    """sudo の後ろの env で固定でも、hook の env で固定でなければ固定とみなさない (AND)。"""

    def test_hook_env_world_still_decides(self):
        # hook の env で project を固定し、sudo の後ろでは消える。`--project p2` を止めるのは hook の env の世界だけ
        os.environ["CLOUDSDK_CORE_PROJECT"] = "p1"  # setUp の patch.dict が戻す
        for accounts in (None, {"github": "me"}):
            if accounts is not None:
                self._write_accounts(accounts)
            for form in (
                "sudo --preserve-env=CLOUDSDK_CORE_ACCOUNT gcloud --project p2 run deploy x",
                "sudo CLOUDSDK_CORE_ACCOUNT=a@example.com gcloud --project p2 run deploy x",
            ):
                with self.subTest(form=form, accounts=accounts):
                    decision, reason = self._decision(form)
                    self.assertEqual(decision, "deny", reason)
            # 対照: project を指さなければ、両方の世界で固定
            form = "sudo --preserve-env=CLOUDSDK_CORE_ACCOUNT gcloud run deploy x"
            with self.subTest(form=form, accounts=accounts):
                self.assertEqual(self._decision(form), ("allow", ""))


class SudoContextOptionTests(_Base):
    """sudo の後ろで、固定と同じ値を指す option だけでは固定とみなさない (README の守らない範囲)。

    deny の固定の案内に、sudo の後ろでの直し方 (sudo -E / --preserve-env=<名前> / sudo の引数の代入) を書いている。
    案内どおりに直した形は固定で通る。
    """

    def test_option_alone_is_not_a_pin_and_the_hint_names_the_fix(self):
        stopped = {
            "sudo aws --profile prod s3 rm s3://b/k": "sudo --preserve-env=AWS_PROFILE を付けるか",
            "sudo gcloud --account a@example.com run deploy x": "sudo --preserve-env=<固定に使う環境変数の名前> を",
            "sudo firebase --project my-proj deploy": "sudo --preserve-env=<その環境変数の名前> を付けるか",
        }
        fixed = [
            "sudo -E aws --profile prod s3 rm s3://b/k",
            "sudo --preserve-env=AWS_PROFILE aws --profile prod s3 rm s3://b/k",
            "sudo AWS_PROFILE=prod aws --profile prod s3 rm s3://b/k",
            "sudo -E gcloud --account a@example.com run deploy x",
            "sudo --preserve-env=CLOUDSDK_CORE_ACCOUNT gcloud --account a@example.com run deploy x",
            "sudo CLOUDSDK_CORE_ACCOUNT=a@example.com gcloud --account a@example.com run deploy x",
            "sudo -E firebase --project my-proj deploy",
            "sudo --preserve-env=XDG_CONFIG_HOME firebase --project my-proj deploy",
            "sudo XDG_CONFIG_HOME=$XDG_CONFIG_HOME firebase --project my-proj deploy",
        ]
        for accounts in (None, {"github": "me"}):
            if accounts is not None:
                self._write_accounts(accounts)
            for form, hint in stopped.items():
                with self.subTest(form=form, accounts=accounts):
                    decision, reason = self._decision(form)
                    self.assertEqual(decision, "deny", reason)
                    self.assertIn(hint, reason)
                    self.assertEqual(reason.count("sudo の後ろでは、"), 1, reason)
            for form in fixed:
                with self.subTest(form=form, accounts=accounts):
                    self.assertEqual(self._decision(form), ("allow", ""))


class SudoWorldDedupTests(_Base):
    """同じ env の sudo の世界は 1 つにする (firebase の固定の判定が段の数 × ディレクトリの数に伸びない)。"""

    def test_firebase_checks_each_world_once_per_directory(self):
        from services import firebase

        n = 12
        store = Path(os.environ["XDG_CONFIG_HOME"]) / "configstore" / "firebase-tools.json"
        active = {os.path.realpath(self.project_dir): "my-proj"}
        for i in range(n):
            d = self.project_dir / f"d{i}"
            d.mkdir()
            (d / "firebase.json").write_text("{}", encoding="utf-8")
            active[os.path.realpath(d)] = "my-proj"
        store.write_text(json.dumps({"activeProjects": active}), encoding="utf-8")
        command = "; ".join(
            f"cd {self.project_dir}/d{i} && sudo --preserve-env=XDG_CONFIG_HOME firebase deploy --only f{i}"
            for i in range(n)
        )
        with mock.patch.object(firebase, "is_pinned", wraps=firebase.is_pinned) as spy:
            self.assertEqual(self._decision(command), ("allow", ""))
        # hook の env と、sudo の後ろの env (どの段も同じ) の 2 つ × ディレクトリ (段ごとの n 個と、起動した repo)
        self.assertLessEqual(spy.call_count, 2 * (n + 1))
        self.assertGreaterEqual(spy.call_count, 2 * n)


class DispatcherWorldTests(unittest.TestCase):
    def test_sudo_worlds_are_unique(self):
        env = {"AWS_PROFILE": "prod", "OTHER": "o"}
        plain = frozenset({(frozenset(), ())})
        kept = frozenset({(frozenset({"AWS_PROFILE"}), ())})
        assigned = frozenset({(frozenset(), (("AWS_PROFILE", "prod"),))})
        other = frozenset({(frozenset({"OTHER"}), ())})
        dev = frozenset({(frozenset(), (("AWS_PROFILE", "dev"),))})
        cases = [
            # 段ごとに同じ記録
            ({"a": plain, "d": plain}, [{}]),
            # 記録は違うが env は同じ (残した値と代入した値が同じ)
            ({"a": kept, "d": assigned}, [{"AWS_PROFILE": "prod"}]),
            # 違う env は残し、最初に現れた順に並べる
            ({"a": other, "d": kept, "e": other}, [{"OTHER": "o"}, {"AWS_PROFILE": "prod"}]),
            # 名前が同じでも値が違えば別の env (まとめると dev の世界の確かめが抜ける)
            ({"a": kept, "d": dev}, [{"AWS_PROFILE": "prod"}, {"AWS_PROFILE": "dev"}]),
        ]
        cands = [("a", "a"), ("d", "d"), ("e", "e")]
        for records, expected in cases:
            with self.subTest(records=records):
                try:
                    got = dispatcher._sudo_worlds(env, cands, records)
                except Exception as e:  # noqa: BLE001
                    self.fail(f"例外: {e!r}")
                self.assertEqual(got, expected)

    def test_sudo_worlds(self):
        env = {"AWS_PROFILE": "prod", "OTHER": "o", "HOME": "/h"}
        cands = [("a", "a"), ("b", "b"), ("c", "c")]
        records = {
            "a": frozenset({(frozenset(), ())}),
            "b": frozenset({(frozenset({"AWS_PROFILE", "MISSING"}), (("X", "1"),))}),
        }
        try:
            got = dispatcher._sudo_worlds(env, cands, records)
        except Exception as e:  # noqa: BLE001
            self.fail(f"例外: {e!r}")
        self.assertEqual(len(got), 2)
        self.assertIn({}, got)
        self.assertIn({"AWS_PROFILE": "prod", "X": "1"}, got)
        self.assertEqual(dispatcher._sudo_worlds(env, cands, None), [])

    def test_unread_marks_are_not_world_values(self):
        """値を読めなかった代入の印 (v0.36.12) は世界の値にしない (`is_pinned` に印の値を渡さない)。"""
        env = {"AWS_PROFILE": "prod"}
        records = {"a": frozenset({(frozenset({"AWS_PROFILE"}), (("AWS_PROFILE", UNREAD), ("X", UNREAD)))})}
        try:
            got = dispatcher._sudo_worlds(env, [("a", "a")], records)
        except Exception as e:  # noqa: BLE001
            self.fail(f"例外: {e!r}")
        self.assertEqual(got, [{"AWS_PROFILE": "prod"}])


if __name__ == "__main__":
    unittest.main()
