"""v0.36.12: シェル経由の wrapper の中身で、代入の直後に空白なしで区切りを続けた形 (`watch 'X=1;aws ...'`) の後ろの CLI を候補にする。

0.36.11 までは、代入の値の終わりを空白とタブでしか読まず (`_assignment_value_end`)、wrapper の中身は区切りで分け直す前に
先頭の代入を読む (`_normalize_segment_chdir` → `_parse_leading_env`) ので、`watch 'X=1;aws s3 rm ...'` の値を `1;aws` と読み、
aws を候補にしていなかった (期待値を登録した世界でも allow、固定のある世界でも `watch 'AWS_PROFILE=dev;aws ...'` を固定で
通していた)。0.36.12 は、既定の読みがその形の値を読んだとき、区切りで値を終える読み (`_GLUED_SEPARATOR_READING`) を足して
候補の和集合を取る (既定の読みの候補は落とさない)。

`MEASURED` は、偽の watch (option を飛ばして `sh -c "<残りを空白で連結>"` を 1 回走らせる)・偽の `npx -c` (`sh -c`)・
env_reset を模した偽の sudo (`-s` は `sh -c`。sudo 自体は起動しない) と偽の aws を PATH の先頭に置いて、bash 3.2
(`/bin/bash`) と `zsh -f` に流したときに、aws が見た `AWS_PROFILE` の値 (呼び出しごと。空は aws が走らない)。起動時の env は
`AWS_PROFILE=prod`。どの形も 2 つのシェルで同じだった。`sudo -s '...'` は、偽の sudo が `NAME=値` の形の最初の引数を sudo の
代入と読むので走らない (実際の sudo も同じく代入と読む)。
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

from core import command_parser, workdir  # noqa: E402
from core.command_parser import (  # noqa: E402
    _glued_separator_at,
    extract_candidate_readings,
    extract_candidates,
    extract_candidates_with_separators,
    sudo_env_candidates,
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

# 形 → aws の呼び出しごとの (CLI, 見た AWS_PROFILE)。生成: 上の偽の wrapper と偽の aws での実測 (bash 3.2 / zsh -f で同じ)
MEASURED = {
    "watch 'X=1;aws s3 rm s3://b/k'": (('aws', 'prod'),),
    "watch 'X=1&&aws s3 rm s3://b/k'": (('aws', 'prod'),),
    "watch 'X=1||aws s3 rm s3://b/k'": (),
    "watch 'X=1|aws s3 rm s3://b/k'": (('aws', 'prod'),),
    "watch 'X=1&aws s3 rm s3://b/k'": (('aws', 'prod'),),
    "watch 'X=1\naws s3 rm s3://b/k'": (('aws', 'prod'),),
    "watch 'AWS_PROFILE=dev;aws s3 rm s3://b/k'": (('aws', 'dev'),),
    "watch 'X=1; aws s3 rm s3://b/k'": (('aws', 'prod'),),
    "watch 'X=1 ;aws s3 rm s3://b/k'": (('aws', 'prod'),),
    "watch 'X=1 && aws s3 rm s3://b/k'": (('aws', 'prod'),),
    "watch 'A=1 X=2;aws s3 rm s3://b/k'": (('aws', 'prod'),),
    "npx -c 'X=1;aws s3 rm s3://b/k'": (('aws', 'prod'),),
    "npx -c 'X=1&&aws s3 rm s3://b/k'": (('aws', 'prod'),),
    "npx -c 'X=1||aws s3 rm s3://b/k'": (),
    "npx -c 'X=1|aws s3 rm s3://b/k'": (('aws', 'prod'),),
    "npx -c 'X=1&aws s3 rm s3://b/k'": (('aws', 'prod'),),
    "npx -c 'X=1\naws s3 rm s3://b/k'": (('aws', 'prod'),),
    "npx -c 'AWS_PROFILE=dev;aws s3 rm s3://b/k'": (('aws', 'dev'),),
    "npx -c 'X=1; aws s3 rm s3://b/k'": (('aws', 'prod'),),
    "npx -c 'X=1 ;aws s3 rm s3://b/k'": (('aws', 'prod'),),
    "npx -c 'X=1 && aws s3 rm s3://b/k'": (('aws', 'prod'),),
    "npx -c 'A=1 X=2;aws s3 rm s3://b/k'": (('aws', 'prod'),),
    "sudo -s 'X=1;aws s3 rm s3://b/k'": (),
    "sudo -s 'X=1&&aws s3 rm s3://b/k'": (),
    "sudo -s 'X=1||aws s3 rm s3://b/k'": (),
    "sudo -s 'X=1|aws s3 rm s3://b/k'": (),
    "sudo -s 'X=1&aws s3 rm s3://b/k'": (),
    "sudo -s 'X=1\naws s3 rm s3://b/k'": (),
    "sudo -s 'AWS_PROFILE=dev;aws s3 rm s3://b/k'": (),
    "sudo -s 'X=1; aws s3 rm s3://b/k'": (),
    "sudo -s 'X=1 ;aws s3 rm s3://b/k'": (),
    "sudo -s 'X=1 && aws s3 rm s3://b/k'": (),
    "sudo -s 'A=1 X=2;aws s3 rm s3://b/k'": (),
    "watch -n 1 'X=1;aws s3 rm s3://b/k'": (('aws', 'prod'),),
    "watch -n 1 'X=1&&aws s3 rm s3://b/k'": (('aws', 'prod'),),
    "watch -n 1 'X=1||aws s3 rm s3://b/k'": (),
    "watch -n 1 'X=1|aws s3 rm s3://b/k'": (('aws', 'prod'),),
    "watch -n 1 'X=1&aws s3 rm s3://b/k'": (('aws', 'prod'),),
    "watch -n 1 'X=1\naws s3 rm s3://b/k'": (('aws', 'prod'),),
    "watch -n 1 'AWS_PROFILE=dev;aws s3 rm s3://b/k'": (('aws', 'dev'),),
    "watch -n 1 'X=1; aws s3 rm s3://b/k'": (('aws', 'prod'),),
    "watch -n 1 'X=1 ;aws s3 rm s3://b/k'": (('aws', 'prod'),),
    "watch -n 1 'X=1 && aws s3 rm s3://b/k'": (('aws', 'prod'),),
    "watch -n 1 'A=1 X=2;aws s3 rm s3://b/k'": (('aws', 'prod'),),
    "watch 'X=/x/cd;aws s3 rm s3://b/k'": (('aws', 'prod'),),
    "watch 'X=/x/pushd;aws s3 rm s3://b/k'": (('aws', 'prod'),),
    "watch 'X=/x/sudo;aws s3 rm s3://b/k'": (('aws', 'prod'),),
    "watch 'X=$(echo /x/cd);aws s3 rm s3://b/k'": (('aws', 'prod'),),
    "watch 'X=`echo a`;aws s3 rm s3://b/k'": (('aws', 'prod'),),
    'watch \'X="a;b";aws s3 rm s3://b/k\'': (('aws', 'prod'),),
    'watch \'X="a;b" aws s3 rm s3://b/k\'': (('aws', 'prod'),),
    "watch 'X=a\\;b aws s3 rm s3://b/k'": (('aws', 'prod'),),
    "watch 'X=a\\;b;aws s3 rm s3://b/k'": (('aws', 'prod'),),
    "watch 'X=${Y:-a;b};aws s3 rm s3://b/k'": (('aws', 'prod'),),
    "watch 'X=1;cd sub;aws s3 rm s3://b/k'": (('aws', 'prod'),),
    "watch 'X=1;sudo aws s3 rm s3://b/k'": (('aws', None),),
    "watch 'AWS_PROFILE=dev;sudo aws s3 rm s3://b/k'": (('aws', None),),
    "watch 'X=1;env aws s3 rm s3://b/k'": (('aws', 'prod'),),
    "watch 'X=1;AWS_PROFILE=dev aws s3 rm s3://b/k'": (('aws', 'dev'),),
    "watch 'X=1;;aws s3 rm s3://b/k'": (),
    "watch 'X=1;\naws s3 rm s3://b/k'": (('aws', 'prod'),),
    "watch 'X=1&>/dev/null aws s3 rm s3://b/k'": (('aws', 'prod'),),
    "watch 'X=1>&2;aws s3 rm s3://b/k'": (('aws', 'prod'),),
    "watch 'a=(1);aws s3 rm s3://b/k'": (('aws', 'prod'),),
    "watch 'X=1#;aws s3 rm s3://b/k'": (('aws', 'prod'),),
    "watch 'X=1;#aws s3 rm s3://b/k'": (),
    "watch 'X=1;true;aws s3 rm s3://b/k'": (('aws', 'prod'),),
    "watch 'X=1 Y=2&&aws s3 rm s3://b/k'": (('aws', 'prod'),),
    "watch 'X=1|&aws s3 rm s3://b/k'": (),
    "watch 'X=$((1+2));aws s3 rm s3://b/k'": (('aws', 'prod'),),
    "watch 'X=a&b aws s3 rm s3://b/k'": (),
    "watch 'X=a\\>&aws s3 rm s3://b/k'": (('aws', 'prod'),),
    "watch 'X=1<&0;aws s3 rm s3://b/k'": (('aws', 'prod'),),
    "watch 'X=1&>/dev/null;aws s3 rm s3://b/k'": (('aws', 'prod'),),
    "watch 'X=a\\\\&aws s3 rm s3://b/k'": (('aws', 'prod'),),
    "watch 'X=1>&2 aws s3 rm s3://b/k'": (('aws', 'prod'),),
    'X=1;aws s3 rm s3://b/k': (('aws', 'prod'),),
    'X=1; aws s3 rm s3://b/k': (('aws', 'prod'),),
    'AWS_PROFILE=dev;aws s3 rm s3://b/k': (('aws', 'dev'),),
    'X=1&&aws s3 rm s3://b/k': (('aws', 'prod'),),
    'X=1;aws s3 cp - s3://b/k <<EOF\nhi\nEOF': (('aws', 'prod'),),
    'AWS_PROFILE=dev;aws s3 cp - s3://b/k <<EOF\nhi\nEOF': (('aws', 'dev'),),
    'cat <<EOF && X=1;aws s3 rm s3://b/k\nhi\nEOF': (('aws', 'prod'),),
    'X=1;cat <<EOF;aws s3 rm s3://b/k\nhi\nEOF': (('aws', 'prod'),),
    "sudo watch 'X=1;aws s3 rm s3://b/k'": (('aws', None),),
    "AWS_PROFILE=prod watch 'X=1;aws s3 rm s3://b/k'": (('aws', 'prod'),),
    'watch "X=1;aws s3 rm s3://b/k"': (('aws', 'prod'),),
    "watch 'X=1;aws s3 rm s3://b/k' && aws s3 ls": (('aws', 'prod'), ('aws', 'prod')),
    'npx -c "AWS_PROFILE=dev;aws s3 rm s3://b/k"': (('aws', 'dev'),),
}


def _cands(command):
    try:
        return extract_candidates(command)
    except Exception as e:  # noqa: BLE001
        raise AssertionError(f"例外: {e!r}") from e


def _aws_cands(command):
    return [(cand, env) for cand, env in _cands(command) if cand.split(None, 1)[:1] == ["aws"]]


class MeasuredCandidateTests(unittest.TestCase):
    def test_the_table_has_both_sides(self):
        runs = [f for f, calls in MEASURED.items() if calls]
        self.assertGreaterEqual(len(runs), 50)
        self.assertGreaterEqual(len(MEASURED) - len(runs), 10)
        # 0.36.11 が候補にしていなかった形 (区切りの直後に次の語) が入っている
        self.assertGreaterEqual(len([f for f in runs if "1;aws" in f or "1&&aws" in f]), 8)

    def test_the_cli_that_runs_is_a_candidate(self):
        for form, calls in MEASURED.items():
            if not calls:
                continue
            with self.subTest(form=form):
                try:
                    found = _aws_cands(form)
                except AssertionError as e:
                    self.fail(str(e))
                self.assertTrue(found, form)

    def test_the_default_reading_is_kept(self):
        """区切りで値を終える読みは足すだけで、既定の読みの候補は全部残る。"""
        for form in MEASURED:
            with self.subTest(form=form):
                try:
                    default = [(cand, env) for cand, env, _sep in extract_candidates_with_separators(form)]
                    merged = _cands(form)
                except Exception as e:  # noqa: BLE001
                    self.fail(f"例外: {e!r}")
                for item in default:
                    self.assertIn(item, merged)


class ReadingTests(unittest.TestCase):
    """区切りで値を終える読みを足すのは、値の直後に空白なしで区切りと次の語が続く形だけ。"""

    def _readings(self, command):
        try:
            return extract_candidate_readings(command)
        except Exception as e:  # noqa: BLE001
            self.fail(f"例外: {e!r}")

    def test_glued_forms_add_one_reading(self):
        for form in (
            f"watch 'X=1;{AWS}'", f"watch 'X=1&&{AWS}'", f"watch 'X=1||{AWS}'", f"watch 'X=1|{AWS}'",
            f"watch 'X=1&{AWS}'", f"watch 'X=1\n{AWS}'", f"npx -c 'X=1;{AWS}'", f"watch 'X=a\\>&{AWS}'",
            f"watch 'X=a\\\\&{AWS}'", f"watch 'X=1<&0;{AWS}'", f"watch 'X=1&>/dev/null;{AWS}'",
        ):
            with self.subTest(form=form):
                readings = self._readings(form)
                self.assertEqual(len(readings), 2)
                self.assertIn((AWS, {}, ""), readings[1])

    def test_other_forms_add_no_reading(self):
        for form in (
            f"watch 'X=1; {AWS}'", f"watch 'X=1 ;{AWS}'", f"watch 'X=1;\t{AWS}'", f"watch 'X=1;\n {AWS}'",
            f"watch 'X=\"a;b\" {AWS}'", f"watch \"X='a;b' {AWS}\"", f"watch 'X=a\\;b {AWS}'",
            f"watch 'X=1&>/dev/null {AWS}'", f"watch 'X=1>&2 {AWS}'", f"watch 'X=1<&0 {AWS}'",
            f"watch 'X=$(a;b) {AWS}'", f"watch 'X=${{Y:-a;b}} {AWS}'", "watch 'X=1;'", "watch 'X=1&'",
            f"X=1;{AWS}", f"X=1&&{AWS}", f"X=1|{AWS}", AWS, f"watch '{AWS}'",
        ):
            with self.subTest(form=form):
                self.assertEqual(len(self._readings(form)), 1)

    def test_an_alternative_reading_also_adds_it(self):
        """既定の読みが引用符を取り違えて形を見ない行 (`$'\\''` の後ろ) も、ANSI-C の読みが見れば足す。"""
        form = f"echo $'\\'' ; watch 'X=1;{AWS}'"
        self.assertIn((AWS, {}), _cands(form))
        command_parser._GLUED_SEPARATOR_SEEN = False
        extract_candidates_with_separators(form)
        self.assertFalse(command_parser._GLUED_SEPARATOR_SEEN)

    def test_the_reading_runs_only_for_the_readings_that_saw_the_form(self):
        """区切りの読みは、その形を読んだ読み (既定 / 別の読み) にだけ重ねる。前の分解が立てた印を持ち越さない。"""
        calls = []
        real = command_parser._glued_separator_reading
        self.addCleanup(setattr, command_parser, "_GLUED_SEPARATOR_SEEN", False)

        def spy(config):
            calls.append(config)
            return real(config)

        with mock.patch.object(command_parser, "_glued_separator_reading", side_effect=spy):
            # 既定の読みだけが形を読む (ANSI-C の読みでは `$'a\'` の引用符が watch の引用符まで続く)
            self.assertIn((AWS, {}), _cands(f"echo $'a\\' ; watch 'X=1;{AWS}'"))
            self.assertEqual(calls, [None])
            # 読みの外の分解が立てた印のまま、形の無いコマンドを読む
            calls.clear()
            extract_candidates_with_separators(f"watch 'X=1;{AWS}'")
            self.assertTrue(command_parser._GLUED_SEPARATOR_SEEN)
            self.assertEqual(len(self._readings(f"watch 'X=1; {AWS}'")), 1)
            self.assertEqual(calls, [])

    def test_sure_chdirs_is_unchanged(self):
        """足す読みは `sure_chdirs` の読みの数に数えない (シェルの読み方の違いではない)。"""
        for form in (f"cd sub && watch 'X=1;{AWS}'", f"cd sub && watch 'X=1; {AWS}'"):
            with self.subTest(form=form):
                self.assertEqual(len(extract_candidate_readings(form, legacy_values=False)), 1)
                self.assertIn("cd sub", workdir.sure_chdirs(form))


class GluedSeparatorAtTests(unittest.TestCase):
    def test_table(self):
        cases = [
            ("X=1;a", 3, True), ("X=1; a", 3, False), ("X=1;", 3, False), ("X=1;\ta", 3, False),
            ("X=1&&a", 3, True), ("X=1||a", 3, True), ("X=1|a", 3, True), ("X=1&a", 3, True),
            ("X=1\na", 3, True), ("X=1\n a", 3, False), ("X=1;\na", 3, True), ("X=1|&a", 3, True),
            ("X=1&>f", 3, False), ("X=1>&2", 4, False), ("X=1<&0", 4, False), ("X=a\\>&b", 5, True),
            ("X=a\\\\>&b", 6, False), ("X=1a", 3, False), ("X=1", 3, False),
        ]
        for text, i, want in cases:
            with self.subTest(text=text, i=i):
                try:
                    got = _glued_separator_at(text, i)
                except Exception as e:  # noqa: BLE001
                    self.fail(f"例外: {e!r}")
                self.assertIs(got, want)


class StageTests(unittest.TestCase):
    """足した読みの段: 代入だけの段と、後ろの CLI の段 (シェルと同じ分け方)。"""

    def test_the_assignments_are_their_own_stage(self):
        cands = _cands(f"watch 'A=1 X=2;{AWS}'")
        self.assertIn(("A=1 X=2", {}), cands)
        self.assertIn((AWS, {}), cands)

    def test_a_value_with_a_path_is_not_a_command(self):
        """代入の値の置換の中のパス (`X=$(/x/cd)`) を、basename に揃えたコマンド (`cd)`) と読まない。"""
        for form in (f"watch 'X=$(/x/cd);{AWS}'", f"watch 'X=`/x/cd`;{AWS}'", f"watch 'X=/x/cd;{AWS}'"):
            with self.subTest(form=form):
                cands = _cands(form)
                self.assertIn((AWS, {}), cands)
                self.assertFalse([c for c, _e in cands if c.startswith("cd")], cands)

    def test_unread_marks_stay_with_the_assignment_stage(self):
        """値を読めない前置きの代入 (`A=$(z)`) は、代入だけの段のもので、後ろの aws の印にしない。"""
        found = unread_env_candidates(f"watch 'A=$(z) X=1;{AWS}'")
        self.assertNotIn(AWS, found)
        self.assertIn((AWS, {}), _cands(f"watch 'A=$(z) X=1;{AWS}'"))

    def test_sudo_runs_only_the_assignment_stage(self):
        """`watch 'sudo NAME=値 X=1;aws ...'` の aws は sudo の外で走る。代入だけの段は代入の値を記録しない。"""
        with mock.patch.dict(os.environ, {"AWS_PROFILE": "prod"}):
            records = sudo_env_candidates(f"watch 'sudo AWS_PROFILE=$AWS_PROFILE X=1;{AWS}'")
        self.assertEqual(records.get("AWS_PROFILE=$AWS_PROFILE X=1"), frozenset({(frozenset(), ())}))
        self.assertNotIn(AWS, records)

    def test_sudo_after_the_stage(self):
        records = sudo_env_candidates(f"watch 'X=1;sudo {AWS}'")
        self.assertEqual(records.get(AWS), frozenset({(frozenset(), ())}))

    def test_gh_after_unreadable_env_operands(self):
        """`env GH_TOKEN=$V X=1;gh ...` の gh は env の外で走る (0.29.9 の読みで分け直す経路も区切りで値を終える)。"""
        self.assertIn(("gh pr create", {}), _cands("watch 'env GH_TOKEN=$V X=1;gh pr create'"))

    def test_an_assignment_in_the_next_stage(self):
        self.assertIn((AWS, {"AWS_PROFILE": "dev"}), _cands(f"watch 'X=1;AWS_PROFILE=dev {AWS}'"))


class _World(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.project_dir = self.tmp / "repo"
        (self.project_dir / ".git").mkdir(parents=True)
        cache = self.tmp / "cache"
        cache.mkdir()
        patcher = mock.patch.dict(
            os.environ,
            {"CLAUDE_PROJECT_DIR": str(self.project_dir), "TMPDIR": str(cache), "AWS_PROFILE": "prod"},
        )
        patcher.start()
        self.addCleanup(patcher.stop)

    def _write_accounts(self, data):
        d = self.project_dir / ".claude" / "cloud-account-guard"
        d.mkdir(parents=True, exist_ok=True)
        (d / "accounts.local.json").write_text(json.dumps(data), encoding="utf-8")

    def _decision(self, command, verify=None):
        seen = []

        def fake(expected, project_dir, env=None, context=None):
            seen.append((os.environ if env is None else env).get("AWS_PROFILE"))
            return verify(seen[-1]) if verify else None

        try:
            with mock.patch("services.aws.verify", side_effect=fake), mock.patch(
                "services.github.verify", return_value=None
            ), mock.patch("subprocess.run", side_effect=AssertionError("CLI は起動しない")):
                result = dispatch(command, str(self.project_dir))
        except Exception as e:  # noqa: BLE001
            self.fail(f"例外: {e!r}")
        if result is None:
            return "allow", seen
        return result["hookSpecificOutput"].get("permissionDecision") or "warn", seen


class DecisionTests(_World):
    def test_registered_world_verifies_the_cli(self):
        self._write_accounts({"aws": "123456789012"})
        for wrap in ("watch '{}'", "npx -c '{}'", "watch \"{}\""):
            form = wrap.format(f"X=1;{AWS}")
            with self.subTest(form=form):
                decision, seen = self._decision(form, verify=lambda v: "不一致")
                self.assertEqual((decision, seen), ("deny", ["prod"]))
        decision, seen = self._decision(f"watch 'X=1;AWS_PROFILE=dev {AWS}'", verify=lambda v: None)
        self.assertEqual((decision, seen), ("allow", ["prod", "dev"]))

    def test_pinned_world_does_not_pin_a_reassigned_identity(self):
        """固定のある世界 (hook の env の `AWS_PROFILE`): 前の段で `AWS_PROFILE` を入れ直した後ろの aws は固定とみなさない。"""
        self._write_accounts({"github": "me"})
        for form in (f"watch 'AWS_PROFILE=dev;{AWS}'", f"npx -c 'AWS_PROFILE=dev;{AWS}'",
                     f"watch 'AWS_PROFILE=dev&&{AWS}'"):
            with self.subTest(form=form):
                self.assertEqual(self._decision(form)[0], "deny")
        for form in (f"watch 'X=1;{AWS}'", f"watch 'X=1&&{AWS}'"):
            with self.subTest(form=form):
                self.assertEqual(self._decision(form)[0], "allow")


if __name__ == "__main__":
    unittest.main()
