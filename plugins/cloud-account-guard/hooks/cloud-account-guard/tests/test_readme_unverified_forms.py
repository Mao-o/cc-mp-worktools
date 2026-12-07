"""README「守らない範囲」の項の例を、今の挙動のまま固定する (特性テスト)。

どれも検証しないと決めた形 (と、止める側の締めすぎとして書いた形) で、判定のコードは変えていない。形ごとに、
検証される対照 (README が「こう書けば検証される」と案内する形) と、検証されない例を並べる。候補になるように
hook を直したら、このテストと README の行を一緒に直す。

1〜5 (wrapper と heredoc の行): 照合した値は、期待値を登録した service の `verify` を差し替えて取る (CLI は
起動しない)。差し替えた `verify` は常に不一致を返すので、検証されれば deny、検証されなければ allow になる。

6〜16 (v0.37.2 以降で README に足した項): 差し替えた `verify` は、identity の値が起動時の値 (`LAUNCH`) のときだけ
一致を返す (sudo が消した後の環境変数の照合を足したかを、2 回目の呼び出しで見分けるため)。期待値が未登録で
固定のある世界 (`_Worlds.pinned`) も使う。各項は、README にその例が書かれていることも確かめる。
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
LAUNCH = "launch"


class _Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.project_dir = self.tmp / "repo"
        (self.project_dir / ".git").mkdir(parents=True)
        cache = self.tmp / "cache"
        cache.mkdir()
        d = self.project_dir / ".claude" / "cloud-account-guard"
        d.mkdir(parents=True)
        (d / "accounts.local.json").write_text(
            json.dumps({"aws": "123456789012", "kubectl": "ctx", "github": "me"}), encoding="utf-8"
        )
        patcher = mock.patch.dict(
            os.environ,
            {"CLAUDE_PROJECT_DIR": str(self.project_dir), "TMPDIR": str(cache), "AWS_PROFILE": LAUNCH},
        )
        patcher.start()
        self.addCleanup(patcher.stop)

    def run_hook(self, command):
        """(判定, 照合された (service, 照合に使った identity env の値) の一覧) を返す。"""
        seen = []

        def fake(name, key):
            def verify(expected, project_dir, env=None, context=None):
                seen.append((name, (os.environ if env is None else env).get(key)))
                return "MISMATCH"
            return verify

        try:
            with mock.patch("services.aws.verify", side_effect=fake("aws", "AWS_PROFILE")), \
                    mock.patch("services.kubectl.verify", side_effect=fake("kubectl", "KUBECONFIG")), \
                    mock.patch("services.github.verify", return_value=None), \
                    mock.patch("subprocess.run", side_effect=AssertionError("CLI は起動しない")):
                result = dispatch(command, str(self.project_dir))
        except Exception as e:  # noqa: BLE001
            self.fail(f"例外: {e!r}")
        if result is None:
            return "allow", seen
        return result["hookSpecificOutput"].get("permissionDecision", "warn"), seen

    def assertNotVerified(self, command):
        decision, seen = self.run_hook(command)
        self.assertEqual((decision, seen), ("allow", []), command)

    def assertVerified(self, command, want):
        decision, seen = self.run_hook(command)
        self.assertEqual((decision, seen), ("deny", want), command)


class QuotedWrapperContentsTests(_Base):
    """1. 引用符で包んだ wrapper の中身に、リダイレクトや heredoc の後ろの段が続く形。"""

    def test_trailing_words_hide_the_quoted_cli(self):
        for command in (
            f"watch 'kubectl delete po x' >/dev/null",
            f"sudo -s '{AWS}' 2>&1",
            f"sudo -i '{AWS}' <<EOF && true\nx\nEOF",
            f"watch '{AWS}' <<EOF && true\nx\nEOF",
            f'watch "{AWS}" >/dev/null',
            f"{{ watch '{AWS}' <<EOF; }}\nx\nEOF",
            f"( sudo -s '{AWS}' <<EOF )\nx\nEOF",
        ):
            with self.subTest(command=command):
                self.assertNotVerified(command)

    def test_whole_quoted_rest_and_plain_separators_are_verified(self):
        decision, seen = self.run_hook("watch 'kubectl delete po x'")
        self.assertEqual((decision, [s for s, _ in seen]), ("deny", ["kubectl"]))
        for command in (
            f"sudo -s '{AWS}'",
            f"sudo -i '{AWS}' <<EOF\nx\nEOF",
            f"watch '{AWS}' | cat",
            f"sudo -s '{AWS}' && true",
            f"sudo -s '{AWS}' ; true",
            # README の案内: リダイレクトを手前に置く / wrapper を使わず直接書く
            f">/dev/null watch '{AWS}'",
            f"{AWS} >/dev/null",
            # npx -c は同じ形でも検証する
            f"npx -c '{AWS}' 2>&1",
            f"npx -c '{AWS}' <<EOF && true\nx\nEOF",
        ):
            with self.subTest(command=command):
                self.assertVerified(command, [("aws", LAUNCH)])


class GhTokenHeredocLineTests(_Base):
    """2. heredoc の行の `gh` の `GH_TOKEN=$(...)` と、後ろの段の値を読めない代入。"""

    def test_later_stage_is_not_verified(self):
        for command in (
            f"GH_TOKEN=$(echo t) gh pr create <<EOF && X=$(echo y) {AWS}\nx\nEOF",
            f"GH_TOKEN=$(echo t) gh pr create <<EOF ; X=$(echo y) {AWS}\nx\nEOF",
            f"GH_TOKEN=$(echo t) gh pr create <<EOF | X=$(echo y) {AWS}\nx\nEOF",
        ):
            with self.subTest(command=command):
                self.assertNotVerified(command)

    def test_neighbouring_forms_are_verified(self):
        for command in (
            # 後ろの段に値を読めない代入が無い
            f"GH_TOKEN=$(echo t) gh pr create <<EOF && {AWS}\nx\nEOF",
            # gh の前置きが静的な値
            f"GH_TOKEN=abc gh pr create <<EOF && X=$(echo y) {AWS}\nx\nEOF",
            # gh の前置きが無い
            f"gh pr create <<EOF && X=$(echo y) {AWS}\nx\nEOF",
            # gh 以外の段に GH_TOKEN
            f"GH_TOKEN=$(echo t) cat <<EOF && X=$(echo y) {AWS}\nx\nEOF",
            # heredoc の行に後ろの段を置かない (README の案内)
            f"GH_TOKEN=$(echo t) gh pr create <<EOF\nx\nEOF\nX=$(echo y) {AWS}",
            f"GH_TOKEN=$(echo t) gh pr create && X=$(echo y) {AWS}",
        ):
            with self.subTest(command=command):
                self.assertVerified(command, [("aws", LAUNCH)])


class WrapperContentsEnvTests(_Base):
    """3. wrapper の中身の最初の段の前置きの代入は、中の全段に継ぐ (実際のシェルでは最初の段だけ)。"""

    def test_first_stage_assignment_is_carried_to_the_cli(self):
        for command in (
            f"watch 'AWS_PROFILE=dev true ; {AWS}'",
            f"watch 'AWS_PROFILE=dev true && {AWS}'",
            f"AWS_PROFILE=dev watch 'true ; {AWS}'",
            # 後ろの段の `;` の前でなく CLI の直前に置いた代入は、その段のもの (README の案内)
            f"watch 'true ; AWS_PROFILE=dev {AWS}'",
        ):
            with self.subTest(command=command):
                self.assertVerified(command, [("aws", "dev")])

    def test_no_assignment_uses_the_launch_value(self):
        self.assertVerified(f"watch 'true ; {AWS}'", [("aws", LAUNCH)])


class BraceHeredocLineTests(_Base):
    """4. 行が `; }` で終わる heredoc の行の `npx -c` の中身が複数の段のとき、外側の前置きの代入を継がない。"""

    def test_multi_stage_contents_lose_the_outer_assignment(self):
        for command in (
            f"{{ AWS_PROFILE=prod npx -c 'true && {AWS}' <<EOF; }}\nx\nEOF",
            f"{{ AWS_PROFILE=prod npx -c 'true ; {AWS}' <<EOF; }}\nx\nEOF",
            f"{{ AWS_PROFILE=prod npx -c 'true && true && {AWS}' <<EOF; }}\nx\nEOF",
        ):
            with self.subTest(command=command):
                self.assertVerified(command, [("aws", LAUNCH)])

    def test_other_shapes_carry_the_outer_assignment(self):
        for command in (
            # 中身が 1 段
            f"{{ AWS_PROFILE=prod npx -c '{AWS}' <<EOF; }}\nx\nEOF",
            # 行が `)` で終わる
            f"( AWS_PROFILE=prod npx -c 'true && {AWS}' <<EOF )\nx\nEOF",
            # `}` を別の行に置く (README の案内)
            f"{{ AWS_PROFILE=prod npx -c 'true && {AWS}' <<EOF\nx\nEOF\n}}",
            # 括弧や波括弧の無い heredoc の行
            f"AWS_PROFILE=prod npx -c 'true && {AWS}' <<EOF\nx\nEOF",
            # 代入を CLI の直前に置く (README の案内)
            f"{{ npx -c 'true && AWS_PROFILE=prod {AWS}' <<EOF; }}\nx\nEOF",
        ):
            with self.subTest(command=command):
                self.assertVerified(command, [("aws", "prod")])


class WatchEscapedSeparatorTests(_Base):
    """5. `watch` に区切りの記号を引用符か `\\` で包んで引数として渡す形 (v0.37.0 で README に足した)。

    `watch` は引数を空白でつないでシェルに渡すので区切りの後ろの `aws s3 rm` も走るが、hook は全体を 1 つの
    `aws s3 ls` (リモート read) と読む。照合はする (不一致) が、警告だけで通す。
    """

    def test_escaped_separator_is_read_as_one_remote_read(self):
        for command in (
            f"watch aws s3 ls \\; {AWS}",
            f"watch aws s3 ls ';' {AWS}",
            f"watch aws s3 ls '&&' {AWS}",
            f"watch aws s3 ls \\&\\& {AWS}",
            f"watch -n 5 aws s3 ls \\; {AWS}",
        ):
            with self.subTest(command=command):
                decision, seen = self.run_hook(command)
                self.assertEqual((decision, seen), ("warn", [("aws", LAUNCH)]), command)

    def test_whole_quoted_command_and_plain_form_are_verified_as_write(self):
        """README の案内: コマンド全体を 1 つの引用符で包む / wrapper を使わずに書く。"""
        for command in (f"watch 'aws s3 ls; {AWS}'", f"aws s3 ls; {AWS}"):
            with self.subTest(command=command):
                self.assertVerified(command, [("aws", LAUNCH)])


README = Path(__file__).resolve().parents[3] / "README.md"
GCLOUD = "gcloud run deploy x"
KUBECTL = "kubectl apply -f x"
FIREBASE = "firebase deploy"


class _Worlds(unittest.TestCase):
    """6〜13 の世界。`registered()` は全 service を登録し、identity の値が `LAUNCH` のときだけ照合が一致する。
    `pinned()` は github だけを登録し、aws / gcloud を環境変数で、firebase を `firebase use` の記録で固定する。
    `nofile()` は期待値のファイルが無く、固定は `pinned()` と同じ。"""

    # service → (verify の差し替え先, 照合の一致を決める identity の env の名前)
    KEYS = {"aws": "AWS_PROFILE", "gcloud": "CLOUDSDK_CORE_ACCOUNT", "kubectl": "KUBECONFIG",
            "firebase": "CAG_TEST_IDENTITY"}

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        # README の例 (`cd ../other` / `cd ../repo`) と同じ名前の並び
        self.project_dir = self.tmp / "repo"
        (self.project_dir / ".git").mkdir(parents=True)
        (self.project_dir / "firebase.json").write_text("{}", encoding="utf-8")
        (self.tmp / "other" / ".git").mkdir(parents=True)
        cache = self.tmp / "cache"
        cache.mkdir()
        self.xdg = self.tmp / "xdg"
        store = self.xdg / "configstore" / "firebase-tools.json"
        store.parent.mkdir(parents=True)
        store.write_text(
            json.dumps({"activeProjects": {os.path.realpath(self.project_dir): "my-proj"}}), encoding="utf-8"
        )
        self._env({"CLAUDE_PROJECT_DIR": str(self.project_dir), "TMPDIR": str(cache)})
        self.contexts = []

    def _env(self, values):
        patcher = mock.patch.dict(os.environ, values)
        patcher.start()
        self.addCleanup(patcher.stop)

    def _accounts(self, data):
        d = self.project_dir / ".claude" / "cloud-account-guard"
        d.mkdir(parents=True, exist_ok=True)
        (d / "accounts.local.json").write_text(json.dumps(data), encoding="utf-8")

    def registered(self):
        self._accounts({"aws": "123456789012", "kubectl": "ctx", "github": "me",
                        "gcloud": {"account": "want@example.com"}, "firebase": "my-proj"})
        self._env({key: LAUNCH for key in self.KEYS.values()})

    def nofile(self):
        accounts = self.project_dir / ".claude" / "cloud-account-guard" / "accounts.local.json"
        if accounts.exists():
            accounts.unlink()
        self._env({"AWS_PROFILE": "prod", "CLOUDSDK_CORE_ACCOUNT": "a@example.com", "XDG_CONFIG_HOME": str(self.xdg)})

    def pinned(self):
        self.nofile()
        self._accounts({"github": "me"})

    def run_hook(self, command):
        """(判定, 照合された (service, 照合に使った identity env の値) の一覧) を返す。"""
        seen = []

        def fake(name):
            key = self.KEYS[name]

            def verify(expected, project_dir, env=None, context=None):
                value = (os.environ if env is None else env).get(key)
                seen.append((name, value))
                self.contexts.append(dict(context or {}))
                return None if value == LAUNCH else "MISMATCH"
            return verify

        # 照合が一致すると成功 cache に残るので、呼び出しごとに空の cache にする
        cache = tempfile.mkdtemp(dir=self.tmp)
        try:
            with mock.patch.dict(os.environ, {"TMPDIR": cache}), \
                    mock.patch("services.aws.verify", side_effect=fake("aws")), \
                    mock.patch("services.gcloud.verify", side_effect=fake("gcloud")), \
                    mock.patch("services.kubectl.verify", side_effect=fake("kubectl")), \
                    mock.patch("services.firebase.verify", side_effect=fake("firebase")), \
                    mock.patch("services.github.verify", return_value=None), \
                    mock.patch("subprocess.run", side_effect=AssertionError("CLI は起動しない")):
                result = dispatch(command, str(self.project_dir))
        except Exception as e:  # noqa: BLE001
            self.fail(f"例外: {e!r}")
        if result is None:
            return "allow", seen
        return result["hookSpecificOutput"].get("permissionDecision", "warn"), seen

    def decision(self, command):
        return self.run_hook(command)[0]

    def assertDocumented(self, *examples):
        """README にその例が (コードの span のまま) 書かれている。"""
        text = README.read_text(encoding="utf-8")
        for example in examples:
            with self.subTest(readme=example):
                self.assertIn(f"`{example}`", text)

    def assertUnverified(self, command):
        self.assertEqual(self.run_hook(command), ("allow", []), command)


class WrapperArgumentExpansionTests(_Worlds):
    """6. wrapper の option の値や引数の展開で、wrapper を剥がせず後ろの CLI が候補にならない形。"""

    def test_readme_has_the_item(self):
        self.assertDocumented(
            f"sudo --preserve-env=$(echo K) {AWS}", f"nice -n $(echo 5) {AWS}", f"timeout $T {AWS}",
        )

    def test_the_cli_is_not_a_candidate(self):
        self.registered()
        for command in (
            f"sudo --preserve-env=$(echo K) {AWS}",
            f"sudo --preserve-env=`echo K` {AWS}",
            f"sudo -C $(echo 3) {AWS}",
            f"nice -n $(echo 5) {AWS}",
            f"echo k | xargs -n $(echo 1) {AWS}",
            f"timeout $T {AWS}",
            f"timeout $(echo 5) {AWS}",
            f"watch -n $N {AWS}",
        ):
            with self.subTest(command=command):
                self.assertUnverified(command)

    def test_neighbouring_forms_are_verified(self):
        """README の対照: `sudo -u $(id -un)` / `sudo --preserve-env=$K` / `nice -n $N` (と展開の無い値)。"""
        self.registered()
        for command in (
            f"sudo -u $(id -un) {AWS}",
            f"sudo --preserve-env=$K {AWS}",
            f"nice -n $N {AWS}",
            f"nice -n 5 {AWS}",
            f"timeout 5 {AWS}",
            f"echo k | xargs -n 1 {AWS}",
        ):
            with self.subTest(command=command):
                decision, seen = self.run_hook(command)
                self.assertIn(("aws", LAUNCH), seen, command)


class DoubleSudoPreserveEnvTests(_Worlds):
    """7. 止める側の締めすぎ: 2 つの sudo の片方の `--preserve-env=` の名前に展開があり、もう片方が identity の変数を残す形。"""

    DOUBLE = (
        f"sudo --preserve-env=$K sudo --preserve-env=AWS_PROFILE {AWS}",
        f"sudo --preserve-env=AWS_PROFILE sudo --preserve-env=$K {AWS}",
    )

    def test_readme_has_the_item(self):
        self.assertDocumented(self.DOUBLE[0], "sudo --preserve-env=$K aws ...")

    def test_registered_world_adds_the_scrubbed_env_check(self):
        self.registered()
        for command in self.DOUBLE:
            with self.subTest(command=command):
                self.assertEqual(self.run_hook(command), ("deny", [("aws", LAUNCH), ("aws", None)]))
        # 1 つの sudo は残す名前を決められないとして照合を足さない
        self.assertEqual(self.run_hook(f"sudo --preserve-env=$K {AWS}"), ("allow", [("aws", LAUNCH)]))

    def test_pinned_world_does_not_count_it_as_pinned(self):
        self.pinned()
        for command in self.DOUBLE + (f"sudo --preserve-env=$K {AWS}",):
            with self.subTest(command=command):
                self.assertEqual(self.decision(command), "deny")
        self.assertEqual(self.decision(f"sudo --preserve-env=AWS_PROFILE sudo --preserve-env=AWS_PROFILE {AWS}"), "allow")


class AnsiCAssignmentValueTests(_Worlds):
    """8. identity env の代入の値を ANSI-C 引用符で書いた形は、値を読めない代入と同じに扱う。"""

    def test_readme_has_the_item(self):
        self.assertDocumented(f"AWS_PROFILE=$'u1' {AWS}", f"AWS_PROFILE=$'prod' {AWS}")

    def test_registered_world_uses_the_launch_value(self):
        self.registered()
        for command in (f"AWS_PROFILE=$'u1' {AWS}", f"env AWS_PROFILE=$'u1' {AWS}", f"sudo AWS_PROFILE=$'u1' {AWS}"):
            with self.subTest(command=command):
                decision, seen = self.run_hook(command)
                self.assertGreaterEqual(len(seen), 1, command)
                self.assertEqual(seen[0], ("aws", LAUNCH), command)
        # 引用符で包むと値を読む (README の対照)
        self.assertEqual(self.run_hook(f"AWS_PROFILE='u1' {AWS}"), ("deny", [("aws", "u1")]))

    def test_pinned_world_does_not_count_the_same_value_as_pinned(self):
        for world in (self.pinned, self.nofile):
            with self.subTest(world=world.__name__):
                world()
                self.assertEqual(self.decision(f"AWS_PROFILE=$'prod' {AWS}"), "deny")
                self.assertEqual(self.decision(f"AWS_PROFILE='prod' {AWS}"), "allow")


class SudoEnvPartlyQuotedAssignmentTests(_Worlds):
    """9. env を消す sudo の後ろの env の引数で、引用符が語の一部だけにかかる代入は名前を読めない語に数える。"""

    def test_readme_has_the_item(self):
        self.assertDocumented(f'sudo env "A"=$x {AWS}', 'sudo env "A=$x" aws ...')

    def test_the_scrubbed_env_check_is_not_added(self):
        self.registered()
        for command in (f'sudo env "A"=$x {AWS}', f'sudo env "A=$x"y {AWS}', f'sudo env $"A=$x" {AWS}'):
            with self.subTest(command=command):
                self.assertEqual(self.run_hook(command), ("allow", [("aws", LAUNCH)]))

    def test_whole_quoted_assignment_adds_the_check(self):
        self.registered()
        for command in (f'sudo env "A=$x" {AWS}', f"sudo env 'A=$x' {AWS}", f"sudo {AWS}"):
            with self.subTest(command=command):
                self.assertEqual(self.run_hook(command), ("deny", [("aws", LAUNCH), ("aws", None)]))


class PinnedQuotedEnvAssignmentTests(_Worlds):
    """10. 止める側の締めすぎ: 固定のある世界で、sudo の無い env の引数の、語全体を引用符で包んだ代入。"""

    def test_readme_has_the_item(self):
        self.assertDocumented(f'env "PATH=$PATH" {AWS}', "env PATH=$PATH aws ...")

    def test_quoted_assignment_is_not_counted_as_pinned(self):
        for world in (self.pinned, self.nofile):
            world()
            for command in (f'env "PATH=$PATH" {AWS}', f"env 'FOO=$x' {AWS}", f"env $'FOO=1' {AWS}",
                            f'env "PATH=$PATH" {GCLOUD}'):
                with self.subTest(command=command, world=world.__name__):
                    self.assertEqual(self.decision(command), "deny")
            for command in (f"env PATH=$PATH {AWS}", f"env FOO=$x {AWS}"):
                with self.subTest(command=command, world=world.__name__):
                    self.assertEqual(self.decision(command), "allow")


class QuotedCommandWordTests(_Worlds):
    """11. コマンドの語 (CLI と wrapper の名前) を引用符で包むか、途中に引用符や `\\` を挟む形。"""

    def test_readme_has_the_item(self):
        self.assertDocumented(f"'aws' {AWS[4:]}", f"echo k | 'xargs' {AWS}", "\\aws")

    def test_the_cli_is_not_a_candidate(self):
        self.registered()
        for command in (
            f"'aws' {AWS[4:]}", f"a''ws {AWS[4:]}", f'"aws" {AWS[4:]}', f"$'aws' {AWS[4:]}", f"aw\\s {AWS[4:]}",
            f"'sudo' {AWS}", f"'nohup' {AWS}", f"no''hup {AWS}", f"'time' {AWS}",
            f"echo k | 'xargs' {AWS}", f"echo k | xa''rgs {AWS}", f"echo k | $'xargs' {AWS}",
            f"echo k | x\\args {AWS}", f"'kubectl' {KUBECTL[8:]}", f"'gcloud' {GCLOUD[7:]}",
        ):
            with self.subTest(command=command):
                self.assertUnverified(command)

    def test_a_leading_backslash_is_stripped(self):
        self.registered()
        for command in (f"\\{AWS}", f"\\sudo {AWS}", f"echo k | \\xargs {AWS}", f"echo k | xargs {AWS}"):
            with self.subTest(command=command):
                decision, seen = self.run_hook(command)
                self.assertIn(("aws", LAUNCH), seen, command)


class ReturningCdTests(_Worlds):
    """12. 外へ出た後に、括弧・条件・`||`・パイプの中の `cd` で起動したリポジトリへ戻る形を、中と判定する。"""

    RETURNS = (
        "cd ../other && (cd ../repo) && {cli}",
        "cd ../other && false && cd ../repo; {cli}",
        "cd ../other && true || cd ../repo; {cli}",
        "cd ../other; cd ../repo | cat; {cli}",
        "cd ../other && if false; then cd ../repo; fi && {cli}",
    )

    def test_readme_has_the_item(self):
        self.assertDocumented(*(form.format(cli=GCLOUD) for form in self.RETURNS))

    def test_outside_section_limits_the_stop_side_claim_to_outbound_cd(self):
        """「起動したリポジトリの外での実行」の節: 括弧・条件・パイプの中の `cd` が止める側に倒れるのは外へ出るときだけ。"""
        text = README.read_text(encoding="utf-8")
        start = text.index("## 起動したリポジトリの外での実行")
        section = text[start:text.index("\n## ", start + 1)]
        flat = " ".join(section.split())
        self.assertIn("内外の判定でこれが止める側に倒れるのは、その `cd` が外へ出るときだけ", flat)
        self.assertIn("`cd ../other && (cd ../repo) && gcloud run deploy x`", flat)
        self.assertNotIn("移動先で走るものとして扱う (止める側に倒れる)", flat)

    def test_pinned_write_outside_is_allowed(self):
        for world in (self.pinned, self.nofile):
            world()
            for form in self.RETURNS:
                for cli in (GCLOUD, AWS):
                    command = form.format(cli=cli)
                    with self.subTest(command=command, world=world.__name__):
                        self.assertEqual(self.decision(command), "allow")
            # 戻らない形は外として止める
            with self.subTest(world=world.__name__):
                self.assertEqual(self.decision(f"cd ../other && {GCLOUD}"), "deny")

    def test_registered_service_is_verified_instead_of_stopped_as_outside(self):
        self.registered()
        for form in self.RETURNS:
            command = form.format(cli=AWS)
            with self.subTest(command=command):
                self.assertEqual(self.run_hook(command), ("allow", [("aws", LAUNCH)]))
        self.assertEqual(self.run_hook(f"cd ../other && {AWS}"), ("deny", []))

    def test_outbound_cd_in_a_subshell_still_stops(self):
        """README の「外へ出る側の `cd` が括弧や条件の中にある形は止める側に倒れる」。"""
        self.pinned()
        for command in (f"(cd ../other) && {GCLOUD}", f"false && cd ../other; {GCLOUD}"):
            with self.subTest(command=command):
                self.assertEqual(self.decision(command), "deny")


class IdentityOptionTests(_Worlds):
    """13. identity を変えるが照合に使わない option (kubectl --user など)。照合はこの option を見ない。"""

    OPTIONS = {
        KUBECTL: ("--user other", "--cluster other", "--server https://k.example", "-s https://k.example",
                  "--token t", "--as other", "--as-group g", "--as-uid u", "--client-certificate c.crt",
                  "--client-key c.key", "--username u", "--password p"),
        GCLOUD: ("--impersonate-service-account sa@x", "--access-token-file /tmp/t"),
        FIREBASE: ("--account other@example.com", "--token t"),
    }

    def test_readme_has_the_item(self):
        self.assertDocumented(
            "kubectl --user other apply -f x", "gcloud --impersonate-service-account sa@x run deploy x",
            *(opt.split()[0] for opts in self.OPTIONS.values() for opt in opts),
        )

    def test_registered_world_verifies_as_without_the_option(self):
        self.registered()
        for base, options in self.OPTIONS.items():
            cli = base.split()[0]
            self.assertEqual(self.run_hook(base), ("allow", [(cli, LAUNCH)]))
            name, rest = base.split(" ", 1)
            for opt in options:
                for command in (f"{name} {opt} {rest}", f"{base} {opt}"):
                    with self.subTest(command=command):
                        self.contexts.clear()
                        self.assertEqual(self.run_hook(command), ("allow", [(cli, LAUNCH)]))
                        self.assertEqual(len(self.contexts), 1)
                        self.assertEqual(set(self.contexts[0]) - {"cwd"}, set(), command)

    def test_pinned_world_keeps_the_pin(self):
        self.pinned()
        for command in (
            "gcloud --impersonate-service-account sa@x run deploy x", f"gcloud --access-token-file /tmp/t {GCLOUD[7:]}",
            f"{FIREBASE} --account other@example.com", f"{FIREBASE} --token t",
        ):
            with self.subTest(command=command):
                self.assertEqual(self.decision(command), "allow")
        # 照合に使う option (固定と違う値) は固定を外す (対照)
        for command in (f"gcloud --account other@example.com {GCLOUD[7:]}", f"{FIREBASE} --project other"):
            with self.subTest(command=command):
                self.assertEqual(self.decision(command), "deny")


class PrecedingExportTests(_Worlds):
    """14. 同じコマンドの前段の `export NAME=値`。照合は起動時の値と行頭の代入で行い、export した値は使わない。"""

    EXPORTED = (
        f"export KUBECONFIG=k.yaml && {KUBECTL}",
        f"export AWS_PROFILE=prod && {AWS}",
    )

    def test_readme_has_the_item(self):
        self.assertDocumented(*self.EXPORTED, f"KUBECONFIG=k.yaml {KUBECTL}", f"AWS_PROFILE=prod {AWS}")

    def test_registered_world_verifies_with_the_launch_value(self):
        self.registered()
        for command, cli in zip(self.EXPORTED, ("kubectl", "aws")):
            with self.subTest(command=command):
                self.assertEqual(self.run_hook(command), ("allow", [(cli, LAUNCH)]))

    def test_the_leading_assignment_is_verified(self):
        self.registered()
        for command, cli, value in ((f"KUBECONFIG=k.yaml {KUBECTL}", "kubectl", "k.yaml"), (f"AWS_PROFILE=prod {AWS}", "aws", "prod")):
            with self.subTest(command=command):
                self.assertEqual(self.run_hook(command), ("deny", [(cli, value)]))

    def test_unpinned_worlds_stop(self):
        for world in (self.pinned, self.nofile):
            world()
            for command in self.EXPORTED:
                with self.subTest(world=world.__name__, command=command):
                    self.assertEqual(self.run_hook(command), ("deny", []))


class GluedRedirectOptionTests(_Worlds):
    """15. context option に貼り付けたリダイレクトと、コマンド語の後ろの `>|`。option を読み落とす。"""

    # (貼り付けた形, 空白で区切った形, service, option 名)
    CASES = (
        (f"{AWS} --profile>/dev/null dev", f"{AWS} --profile dev >/dev/null", "aws", "profile"),
        (f"{KUBECTL} --context>/dev/null other", f"{KUBECTL} --context other >/dev/null", "kubectl", "context"),
        (f"{KUBECTL} --kubeconfig>/dev/null k.yaml", f"{KUBECTL} --kubeconfig k.yaml >/dev/null", "kubectl", "kubeconfig"),
        (f"{GCLOUD} --configuration>/dev/null c", f"{GCLOUD} --configuration c >/dev/null", "gcloud", "configuration"),
        (f"{GCLOUD} --account>/dev/null a@example.com", f"{GCLOUD} --account a@example.com >/dev/null", "gcloud", "account"),
        (f"{GCLOUD} --project>/dev/null p", f"{GCLOUD} --project p >/dev/null", "gcloud", "project"),
    )
    PIPE_CLOBBER = (
        (f"{AWS} >| out --profile dev", "aws", "profile"),
        (f"{KUBECTL} >| out --context other", "kubectl", "context"),
        (f"{GCLOUD} >| out --project p", "gcloud", "project"),
    )

    def test_readme_has_the_item(self):
        self.assertDocumented(
            f"{AWS} --profile>/dev/null dev", f"{KUBECTL} --context>/dev/null other",
            f"{GCLOUD} --project>/dev/null p", f"{AWS} >| out --profile dev", f"{AWS} --profile dev >/dev/null",
        )

    def test_the_option_is_not_read_and_the_launch_value_is_verified(self):
        self.registered()
        for command, _, cli, _ in self.CASES:
            with self.subTest(command=command):
                self.contexts.clear()
                self.assertEqual(self.run_hook(command), ("allow", [(cli, LAUNCH)]))
                self.assertEqual(len(self.contexts), 1)
                self.assertEqual(set(self.contexts[0]) - {"cwd"}, set(), command)
        for command, cli, _ in self.PIPE_CLOBBER:
            with self.subTest(command=command):
                self.contexts.clear()
                self.assertEqual(self.run_hook(command), ("allow", [(cli, LAUNCH)]))
                self.assertEqual(len(self.contexts), 1)
                self.assertEqual(set(self.contexts[0]) - {"cwd"}, set(), command)

    def test_spaced_forms_read_the_option(self):
        self.registered()
        for _, command, cli, name in self.CASES:
            with self.subTest(command=command):
                self.contexts.clear()
                self.assertEqual(self.run_hook(command), ("allow", [(cli, LAUNCH)]))
                self.assertEqual(len(self.contexts), 1)
                self.assertIn(name, self.contexts[0], command)

    def test_pinned_world_passes_the_unread_option(self):
        self.pinned()
        for command in (f"{AWS} --profile>/dev/null dev", f"{AWS} >| out --profile dev",
                        f"{GCLOUD} --project>/dev/null p", f"{GCLOUD} >| out --project p"):
            with self.subTest(command=command):
                self.assertEqual(self.run_hook(command), ("allow", []))
        # 対照: 空白で区切ると option を読み、固定と違う値は固定を外して止める
        self.assertEqual(self.run_hook(f"{AWS} --profile dev >/dev/null"), ("deny", []))


class GlobbedOptionNameTests(_Worlds):
    """16. context option の名前に書いた glob。シェルは展開するが、hook は書かれた語のまま読む。"""

    GLOBBED = (
        (f"{AWS} --prof?le dev", "aws", "profile"),
        (f"{AWS} --profil[e] dev", "aws", "profile"),
        (f"{KUBECTL} --contex? other", "kubectl", "context"),
        (f"{GCLOUD} --configuratio? dev", "gcloud", "configuration"),
        (f"{GCLOUD} --projec* p", "gcloud", "project"),
    )

    def test_readme_has_the_item(self):
        self.assertDocumented(f"{AWS} --prof?le dev", f"{KUBECTL} --contex? other", f"{GCLOUD} --configuratio? dev")

    def test_the_option_is_not_read_and_the_launch_value_is_verified(self):
        self.registered()
        for command, cli, _ in self.GLOBBED:
            with self.subTest(command=command):
                self.contexts.clear()
                self.assertEqual(self.run_hook(command), ("allow", [(cli, LAUNCH)]))
                self.assertEqual(len(self.contexts), 1)
                self.assertEqual(set(self.contexts[0]) - {"cwd"}, set(), command)

    def test_the_plain_name_is_read(self):
        self.registered()
        for command, cli, name in self.GLOBBED:
            plain = command.replace("--prof?le", "--profile").replace("--profil[e]", "--profile") \
                .replace("--contex?", "--context").replace("--configuratio?", "--configuration") \
                .replace("--projec*", "--project")
            with self.subTest(command=plain):
                self.contexts.clear()
                self.assertEqual(self.run_hook(plain), ("allow", [(cli, LAUNCH)]))
                self.assertEqual(len(self.contexts), 1)
                self.assertIn(name, self.contexts[0], plain)


class SubstitutionInAssignmentTests(_Worlds):
    """17. 代入の値の置換の中のクラウド CLI。値を引用符で包まず (置換の前にもコマンド語にも引用符を置かず)、`$(` /
    バッククォートの直後にパス付きのコマンド語を置いた形だけ検出し、素の名前の形・値を引用符で包んだ形・`$(` の直後に
    空白を置いた形・置換の最初の語が CLI でない形は、パス付きでも検出しない。"""

    PATH_FORMS = (
        ("X=$(/usr/bin/firebase deploy)", "firebase"),
        (f"X=$(/usr/bin/{AWS})", "aws"),
        (f"X=`/usr/bin/{AWS}`", "aws"),
        ("X=$(/usr/bin/kubectl delete po x)", "kubectl"),
        # コマンド語より後ろの引用符は検出を妨げない
        ("X=$(/usr/bin/aws s3 rm 's3://b/k')", "aws"),
    )
    BARE_FORMS = (
        "X=$(firebase deploy)",
        f"X=$({AWS})",
        f"X=`{AWS}`",
        "X=$(kubectl delete po x)",
        f"echo $(/usr/bin/{AWS})",
        f"echo $({AWS})",
        # パス付きでも検出しない形
        f'X="$(/usr/bin/{AWS})"',
        f'X="`/usr/bin/{AWS}`"',
        f'X=a"b"$(/usr/bin/{AWS})',
        f"X=$( /usr/bin/{AWS})",
        f"X=$(sudo /usr/bin/{AWS})",
        f"X=$(true; /usr/bin/{AWS})",
        f"X=$(cd d && /usr/bin/{AWS})",
        f"X=$(FOO=1 /usr/bin/{AWS})",
    )

    def test_readme_has_the_item(self):
        self.assertDocumented(
            "X=$(/usr/bin/firebase deploy)", "X=$(firebase deploy)", f"X=$({AWS})", f"echo $(/usr/bin/{AWS})",
            f'X="$(/usr/bin/{AWS})"', f"X=$( /usr/bin/{AWS})", f"X=$(sudo /usr/bin/{AWS})",
            f"X=$(true; /usr/bin/{AWS})", f"X=$(cd d && /usr/bin/{AWS})", f"X=$(FOO=1 /usr/bin/{AWS})",
        )

    def test_path_forms_are_detected(self):
        self.registered()
        for command, cli in self.PATH_FORMS:
            with self.subTest(command=command):
                self.assertEqual(self.run_hook(command), ("allow", [(cli, LAUNCH)]))

    def test_bare_name_forms_are_not_detected(self):
        for world in (self.registered, self.pinned, self.nofile):
            world()
            for command in self.BARE_FORMS:
                with self.subTest(world=world.__name__, command=command):
                    self.assertUnverified(command)

    def test_following_command_is_still_verified(self):
        self.registered()
        decision, seen = self.run_hook(f"X=$(/usr/bin/firebase deploy) {AWS}")
        self.assertEqual((decision, sorted(seen)), ("allow", [("aws", LAUNCH), ("firebase", LAUNCH)]))
        self.assertEqual(self.run_hook(f"X=$({AWS}) {AWS}"), ("allow", [("aws", LAUNCH)]))


if __name__ == "__main__":
    unittest.main()
