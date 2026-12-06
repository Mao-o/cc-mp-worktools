"""v0.19.0: ディレクトリ単位の固定 (期待値の代わり) と起動リポジトリの外での実行。"""
from __future__ import annotations

import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import _testutil  # noqa: F401

from core import cli_config, workdir  # noqa: E402
from core.dispatcher import dispatch  # noqa: E402
from services import aws, firebase, gcloud  # noqa: E402

_ISOLATION = None
_ISOLATION_ROOT = None


def setUpModule():
    """実環境の `$HOME` / CLI 設定 / モード env を読ませない (test_dispatcher と同じ)。"""
    global _ISOLATION, _ISOLATION_ROOT
    _ISOLATION_ROOT = tempfile.mkdtemp()
    _ISOLATION = _testutil.start_isolation(Path(_ISOLATION_ROOT))


def tearDownModule():
    if _ISOLATION is not None:
        _ISOLATION.stop()
    if _ISOLATION_ROOT is not None:
        shutil.rmtree(_ISOLATION_ROOT, ignore_errors=True)


def _reason(result) -> str:
    return result["hookSpecificOutput"].get("permissionDecisionReason", "")


def _decision(result):
    if result is None:
        return None
    return result["hookSpecificOutput"].get("permissionDecision")


class _Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.project_dir = self.tmp / "repo"
        (self.project_dir / ".git").mkdir(parents=True)
        (self.project_dir / "sub").mkdir()
        self.other_dir = self.tmp / "other"
        (self.other_dir / ".git").mkdir(parents=True)
        cache_tmp = self.tmp / "cache"
        cache_tmp.mkdir()
        patcher = mock.patch.dict(
            os.environ,
            {"CLAUDE_PROJECT_DIR": str(self.project_dir), "TMPDIR": str(cache_tmp)},
        )
        patcher.start()
        self.addCleanup(patcher.stop)

    def _write_accounts(self, data: dict, base: Path | None = None) -> None:
        d = (base or self.project_dir) / ".claude" / "cloud-account-guard"
        d.mkdir(parents=True, exist_ok=True)
        (d / "accounts.local.json").write_text(json.dumps(data), encoding="utf-8")

    def _env(self, **values):
        p = mock.patch.dict(os.environ, values)
        p.start()
        self.addCleanup(p.stop)


class TestWorkdir(unittest.TestCase):
    def test_launch_root_is_git_toplevel(self):
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, True)
        (tmp / "r" / ".git").mkdir(parents=True)
        (tmp / "r" / "a" / "b").mkdir(parents=True)
        self.assertEqual(
            workdir.launch_root(str(tmp / "r" / "a" / "b")), (tmp / "r").resolve()
        )

    def test_linked_worktree_under_the_repo_is_inside(self):
        """`isolation: worktree` の subagent は main の下の worktree (`.git` はファイル) で動く。"""
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, True)
        (tmp / "r" / ".git").mkdir(parents=True)
        wt = tmp / "r" / ".claude" / "worktrees" / "agent-x"
        wt.mkdir(parents=True)
        (wt / ".git").write_text("gitdir: ../../../.git/worktrees/agent-x\n", encoding="utf-8")
        root = workdir.launch_root(str(tmp / "r"))
        self.assertTrue(workdir.is_inside(str(wt), root))

    def test_launch_root_does_not_climb_into_home(self):
        """ホームが git 管理 (dotfiles) でも、ホームをルートにしない。"""
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, True)
        (tmp / ".git").mkdir()
        (tmp / "dev" / "a").mkdir(parents=True)
        with mock.patch.dict(os.environ, {"HOME": str(tmp)}):
            root = workdir.launch_root(str(tmp / "dev" / "a"))
        self.assertEqual(root, (tmp / "dev" / "a").resolve())

    def test_launch_root_without_git_is_the_directory(self):
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, True)
        self.assertEqual(workdir.launch_root(str(tmp)), tmp.resolve())

    def test_segment_dirs(self):
        cases = {
            "gh pr create": "/w",
            "cd sub && gh pr create": "/w/sub",
            "cd /x && gh pr create": "/x",
            "pushd ../y; gh pr create": "/y",
            "cd -P /x && gh pr create": "/x",
        }
        for command, want in cases.items():
            with self.subTest(command=command):
                self.assertEqual(
                    workdir.segment_dirs(command, "/w")["gh pr create"], {want}
                )

    def test_unresolvable_cd_is_unknown(self):
        for command in (
            'cd "$D" && gh pr create',
            "cd - && gh pr create",
            "cd ~other && gh pr create",
            "cd x* && gh pr create",
            "popd; gh pr create",
            "cd a b && gh pr create",
            "cd `pwd` && gh pr create",
        ):
            with self.subTest(command=command):
                self.assertEqual(
                    workdir.segment_dirs(command, "/w")["gh pr create"], {None}
                )

    def test_bare_cd_goes_home(self):
        with mock.patch.dict(os.environ, {"HOME": "/h"}):
            self.assertEqual(
                workdir.segment_dirs("cd; gh pr create", "/w")["gh pr create"], {"/h"}
            )

    def test_is_inside(self):
        root = Path("/r")
        self.assertTrue(workdir.is_inside("/r", root))
        self.assertTrue(workdir.is_inside("/r/a", root))
        self.assertFalse(workdir.is_inside("/rr", root))
        self.assertFalse(workdir.is_inside(None, root))


class TestPinnedPredicates(unittest.TestCase):
    def test_gcloud_account_env(self):
        self.assertTrue(gcloud.is_pinned({"CLOUDSDK_CORE_ACCOUNT": "a@example.com"}, "/p"))
        self.assertFalse(gcloud.is_pinned({"CLOUDSDK_CORE_ACCOUNT": " "}, "/p"))
        self.assertFalse(gcloud.is_pinned({"CLOUDSDK_CORE_PROJECT": "p"}, "/p"))
        self.assertFalse(gcloud.is_pinned({}, "/p"))

    def test_gcloud_named_configuration_with_account(self):
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, True)
        (tmp / "configurations").mkdir()
        (tmp / "configurations" / "config_work").write_text(
            "[core]\naccount = a@example.com\n", encoding="utf-8"
        )
        (tmp / "configurations" / "config_noacct").write_text(
            "[core]\nproject = p\n", encoding="utf-8"
        )
        base = {"CLOUDSDK_CONFIG": str(tmp), "HOME": os.environ.get("HOME", "")}
        self.assertTrue(gcloud.is_pinned({**base, "CLOUDSDK_ACTIVE_CONFIG_NAME": "work"}, "/p"))
        self.assertFalse(gcloud.is_pinned({**base, "CLOUDSDK_ACTIVE_CONFIG_NAME": "noacct"}, "/p"))
        # 空の CLOUDSDK_CORE_ACCOUNT は構成の account を打ち消す
        self.assertFalse(
            gcloud.is_pinned(
                {**base, "CLOUDSDK_ACTIVE_CONFIG_NAME": "work", "CLOUDSDK_CORE_ACCOUNT": ""},
                "/p",
            )
        )

    def test_aws_profile_only(self):
        self.assertTrue(aws.is_pinned({"AWS_PROFILE": "prod"}, "/p"))
        self.assertFalse(aws.is_pinned({"AWS_ACCESS_KEY_ID": "AKIA..."}, "/p"))
        self.assertFalse(aws.is_pinned({"AWS_PROFILE": ""}, "/p"))

    def test_firebase_pin_action(self):
        self.assertTrue(firebase.is_pin_action("firebase use prod"))
        self.assertTrue(firebase.is_pin_action("firebase use prod --non-interactive"))
        self.assertFalse(firebase.is_pin_action("firebase use --add"))
        self.assertFalse(firebase.is_pin_action("firebase use prod --project x"))
        self.assertFalse(firebase.is_pin_action("firebase deploy"))


class TestUnregisteredButPinned(_Base):
    def test_gcloud_pinned_by_env_passes_without_key(self):
        self._write_accounts({"github": "me"})
        self._env(CLOUDSDK_CORE_ACCOUNT="a@example.com")
        with mock.patch("subprocess.run") as run:
            self.assertIsNone(dispatch("gcloud billing projects link p --billing-account=x", str(self.project_dir)))
        self.assertFalse(run.called)

    def test_gcloud_pinned_without_any_accounts_file(self):
        self._env(CLOUDSDK_CORE_ACCOUNT="a@example.com")
        self.assertIsNone(dispatch("gcloud run deploy", str(self.project_dir)))

    def test_inline_profile_does_not_count_as_pinned(self):
        """行頭のインライン env はその実行だけの指定で、ディレクトリ単位の固定ではない。"""
        self._write_accounts({"github": "me"})
        result = dispatch("AWS_PROFILE=prod aws s3 rm s3://b/x", str(self.project_dir))
        self.assertEqual(_decision(result), "deny")

    def test_inline_value_equal_to_launch_env_keeps_pinned(self):
        self._write_accounts({"github": "me"})
        self._env(AWS_PROFILE="prod")
        self.assertIsNone(dispatch("AWS_PROFILE=prod aws s3 rm s3://b/x", str(self.project_dir)))

    def test_inline_override_of_pinned_env_is_denied(self):
        self._write_accounts({"github": "me"})
        self._env(CLOUDSDK_CORE_ACCOUNT="a@example.com")
        result = dispatch(
            "CLOUDSDK_CORE_ACCOUNT=other@example.com gcloud run deploy", str(self.project_dir)
        )
        self.assertEqual(_decision(result), "deny")

    def test_env_changed_earlier_in_the_command_is_not_pinned(self):
        self._write_accounts({"github": "me"})
        self._env(CLOUDSDK_CORE_ACCOUNT="a@example.com", AWS_PROFILE="prod")
        for command in (
            "export CLOUDSDK_CORE_ACCOUNT=other@example.com && gcloud run deploy",
            "CLOUDSDK_CORE_ACCOUNT=other@example.com; gcloud run deploy",
            "unset CLOUDSDK_CORE_ACCOUNT; gcloud run deploy",
            "source .env && gcloud run deploy",
            "declare -x AWS_PROFILE=other; aws s3 rm s3://b/x",
            "export AWS_REGION=x AWS_PROFILE=other; aws s3 rm s3://b/x",
            # 値を読めない代入の後ろに代入が続く、代入だけのセグメント (v0.29.10)
            "CLOUDSDK_CORE_ACCOUNT=$(z) X=1; gcloud run deploy",
            "AWS_PROFILE=$(z) X=1; aws s3 rm s3://b/x",
            "AWS_PROFILE=`z` X=1; aws s3 rm s3://b/x",
            "AWS_PROFILE=$((1)) X=1; aws s3 rm s3://b/x",
        ):
            with self.subTest(command=command):
                self.assertEqual(_decision(dispatch(command, str(self.project_dir))), "deny")

    def test_temporary_assignment_with_unreadable_quote_keeps_pinned(self):
        """`X=$(echo $'\\'') true` の X は true だけの env (bash 3.2 / zsh -f とも aws は hook の env で走る)。

        0.29.9 は代入を剥がさずに残した断片を shlex で読めず、env の変更を不明として止めていた (v0.29.10)。
        """
        self._write_accounts({"github": "me"})
        self._env(CLOUDSDK_CORE_ACCOUNT="a@example.com", AWS_PROFILE="prod")
        for command in (
            "X=$(echo $'\\'') true; aws s3 rm s3://b/x",
            "X=$(echo $'\\'') true; gcloud run deploy",
            "AWS_PROFILE=$(echo $'\\'') true; aws s3 rm s3://b/x",
        ):
            with self.subTest(command=command):
                self.assertIsNone(dispatch(command, str(self.project_dir)))

    def test_unrelated_env_change_keeps_pinned(self):
        self._write_accounts({"github": "me"})
        self._env(CLOUDSDK_CORE_ACCOUNT="a@example.com")
        self.assertIsNone(dispatch("export FOO=1 && gcloud run deploy", str(self.project_dir)))

    def test_firebaserc_default_alone_is_not_pinned(self):
        """commit される `.firebaserc` の default は固定とみなさない (利用者の選択ではない)。"""
        self._write_accounts({"github": "me"})
        (self.project_dir / ".firebaserc").write_text(
            '{"projects": {"default": "shared-proj"}}', encoding="utf-8"
        )
        with mock.patch("subprocess.run", side_effect=FileNotFoundError):
            result = dispatch("firebase deploy", str(self.project_dir))
        self.assertEqual(_decision(result), "deny")
        # 固定の単位は firebase-tools の記録どおり project root (作業ディレクトリではない)
        self.assertIn(
            "project を project root (firebase.json のあるディレクトリ) ごとに固定するには、"
            "そこで firebase use", _reason(result),
        )

    def test_firebase_use_record_is_pinned(self):
        self._write_accounts({"github": "me"})
        store = Path(os.environ["XDG_CONFIG_HOME"]) / "configstore"
        store.mkdir(parents=True, exist_ok=True)
        (store / "firebase-tools.json").write_text(
            json.dumps({"activeProjects": {str(self.project_dir.resolve()): "my-proj"}}),
            encoding="utf-8",
        )
        self.assertIsNone(dispatch("firebase deploy", str(self.project_dir)))

    def test_unpinned_gcloud_is_denied_with_pin_hint(self):
        self._write_accounts({"github": "me"})
        result = dispatch("gcloud run deploy", str(self.project_dir))
        self.assertEqual(_decision(result), "deny")
        reason = _reason(result)
        self.assertIn('"gcloud" キーがありません', reason)
        self.assertIn("CLOUDSDK_CORE_ACCOUNT", reason)
        self.assertIn("set --service gcloud", reason)

    def test_pin_hint_names_the_context_options_that_break_a_pin(self):
        """固定の案内に、固定と違う値を指す context option は固定とみなされないことを足した (v0.36.9)。

        文面は静的で、判定は変えない。固定のある世界で、3 service を 1 コマンドに並べた最長の形でも、文面が
        permissionDecisionReason として十分に小さい (実測の最長は約 4.6KB。v0.36.11 で sudo の後ろでの直し方の 1 文を
        足す前は約 3.8KB) ことを見る。値は出さない。
        """
        self._write_accounts({"github": "me"})
        # チケットの再現: 固定のある世界で、option が固定と違う値を指して deny される
        self._env(AWS_PROFILE="dev", CLOUDSDK_CORE_ACCOUNT="a@example.com")
        store = Path(os.environ["XDG_CONFIG_HOME"]) / "configstore"
        store.mkdir(parents=True, exist_ok=True)
        (store / "firebase-tools.json").write_text(
            json.dumps({"activeProjects": {str(self.project_dir.resolve()): "my-proj"}}),
            encoding="utf-8",
        )
        with mock.patch("subprocess.run", side_effect=FileNotFoundError):
            for control in ("aws s3 rm s3://b/k", "gcloud run deploy", "firebase deploy"):
                with self.subTest(control=control):
                    self.assertIsNone(dispatch(control, str(self.project_dir)))
        expected = {
            "aws --profile prod s3 rm s3://b/k": ("--profile",),
            "gcloud --account x@example.com run deploy": ("--account / --configuration / --project",),
            "firebase --project prod-p deploy": ("--project / -P",),
        }
        for command, options in expected.items():
            with self.subTest(command=command), mock.patch("subprocess.run", side_effect=FileNotFoundError):
                result = dispatch(command, str(self.project_dir))
                self.assertEqual(_decision(result), "deny")
                reason = _reason(result)
                for option in options:
                    self.assertIn(f"コマンドの {option} が固定と違う値を指すと", reason)
                self.assertIn("その option を外すか、固定と同じ値にしてください", reason)
                # v0.36.11: sudo の後ろでの直し方 (静的な 1 文。sudo の無いコマンドの deny にも出る)
                self.assertEqual(reason.count("sudo の後ろでは、"), 1, reason)
                self.assertIn("sudo -E か sudo --preserve-env=", reason)
        longest = "aws --profile prod s3 rm s3://b/k; gcloud --account x@example.com run deploy; firebase --project prod-p deploy"
        with mock.patch("subprocess.run", side_effect=FileNotFoundError):
            reason = _reason(dispatch(longest, str(self.project_dir)))
        self.assertEqual(reason.count("その option を外すか、固定と同じ値にしてください"), 3)
        self.assertEqual(reason.count("sudo の後ろでは、"), 3)
        self.assertLess(len(reason.encode("utf-8")), 8192)
        for value in ("prod-p", "x@example.com", "a@example.com"):
            self.assertNotIn(value, reason)

    def test_pin_hint_names_prefix_assignment_and_preceding_change(self):
        """固定の案内に、前置きの代入と前段の変更で固定が外れることを書いた (v0.37.4)。

        文面は静的で、判定は変えない。判定 (`dispatcher._pinned`) は、service の identity の環境変数 (固定に使う変数に
        限らない。aws は `AWS_` で始まる全部と `HOME`) を起動時と違う値にする前置きの代入と、前段の export / unset /
        代入で固定を外す。固定のある世界 (期待値は未登録) で、3 service それぞれ、そうして deny したときの文面がその
        原因に触れ、案内どおりに書き直した形 (代入と前段を外し、option で渡す) が通ることを見る。3 service を並べた
        最長の形も 8192 バイトに収まり、値は出さない。
        """
        self._write_accounts({"github": "me"})
        self._env(AWS_PROFILE="dev", CLOUDSDK_CORE_ACCOUNT="a@example.com")
        store = Path(os.environ["XDG_CONFIG_HOME"]) / "configstore"
        store.mkdir(parents=True, exist_ok=True)
        (store / "firebase-tools.json").write_text(
            json.dumps({"activeProjects": {str(self.project_dir.resolve()): "my-proj"}}),
            encoding="utf-8",
        )
        # 案内どおりに書き直した形と、起動時と同じ値の前置きの代入は、固定のまま通る
        for control in (
            "AWS_PROFILE=dev aws s3 rm s3://b/k",
            "aws --region us-west-2 s3 rm s3://b/k",
            "aws --no-cli-pager s3 rm s3://b/k",
            "CLOUDSDK_CORE_ACCOUNT=a@example.com gcloud run deploy svc",
            "gcloud run deploy svc --quiet",
            "firebase deploy",
        ):
            with self.subTest(control=control), mock.patch("subprocess.run", side_effect=FileNotFoundError):
                self.assertIsNone(dispatch(control, str(self.project_dir)))
        causes = {
            "aws": "(AWS_PROFILE=<値> / AWS_REGION=<値> / AWS_PAGER= など、AWS_ で始まる環境変数と HOME) が起動時と違う値のとき",
            "gcloud": "CLOUDSDK_ で始まる環境変数と HOME / GOOGLE_CLOUD_PROJECT",
            "firebase": "(XDG_CONFIG_HOME / HOME / FIREBASE_TOKEN / GOOGLE_APPLICATION_CREDENTIALS) が起動時と違う値のとき",
        }
        fixes = {
            "aws": "region などは option (--region など) で指定してください",
            "gcloud": "プロパティは option (--quiet など) で指定してください",
            "firebase": "その代入と前段の export / unset / 代入は外してください",
        }
        commands = {
            "AWS_REGION=us-west-2 aws s3 rm s3://b/k": "aws",
            "AWS_PAGER= aws s3 rm s3://b/k": "aws",
            "export AWS_REGION=us-west-2; aws s3 rm s3://b/k": "aws",
            "AWS_PROFILE=prod aws s3 rm s3://b/k": "aws",
            "export AWS_PROFILE=prod; aws s3 rm s3://b/k": "aws",
            "unset AWS_PAGER; aws s3 rm s3://b/k": "aws",
            "HOME=/tmp/h aws s3 rm s3://b/k": "aws",
            "CLOUDSDK_CORE_DISABLE_PROMPTS=1 gcloud run deploy svc": "gcloud",
            "export CLOUDSDK_CORE_ACCOUNT=x@example.com; gcloud run deploy": "gcloud",
            "GOOGLE_CLOUD_PROJECT=x gcloud run deploy svc": "gcloud",
            "FIREBASE_TOKEN=t firebase deploy": "firebase",
            "GOOGLE_APPLICATION_CREDENTIALS=/k.json firebase deploy": "firebase",
            "export XDG_CONFIG_HOME=/tmp/x; firebase deploy": "firebase",
        }
        prior = "同じコマンドの前段でそれらを export / unset / 代入しているときも固定とみなされません"
        same = "(起動時と同じ値の代入は固定のままです)"
        for command, service in commands.items():
            with self.subTest(command=command), mock.patch("subprocess.run", side_effect=FileNotFoundError):
                result = dispatch(command, str(self.project_dir))
                self.assertEqual(_decision(result), "deny")
                reason = _reason(result)
                self.assertEqual(reason.count(causes[service]), 1, reason)
                self.assertEqual(reason.count(prior), 1, reason)
                self.assertEqual(reason.count(fixes[service]), 1, reason)
                self.assertEqual(reason.count(same), 1, reason)
        longest = (
            "sudo AWS_PROFILE=prod aws s3 rm s3://b/k; sudo CLOUDSDK_CORE_ACCOUNT=x@example.com gcloud run deploy svc; "
            "sudo FIREBASE_TOKEN=t firebase deploy; kubectl delete po x; gh pr create"
        )
        with mock.patch("subprocess.run", side_effect=FileNotFoundError):
            result = dispatch(longest, str(self.project_dir))
        self.assertEqual(_decision(result), "deny")
        reason = _reason(result)
        self.assertEqual(reason.count(prior), 3, reason)
        self.assertEqual(reason.count(same), 3, reason)
        self.assertLess(len(reason.encode("utf-8")), 8192)
        # 固定の値は出さない (起動時の env の値)
        self.assertNotIn("a@example.com", reason)

    def test_pin_hint_names_every_identity_env(self):
        """固定の案内が、判定が固定を外す環境変数 (service の `IDENTITY_ENV_PREFIXES` / `IDENTITY_ENV_VARS`) を全部挙げている
        (v0.37.4)。identity の変数を足したら、案内も一緒に直す。gcloud は Windows の集合 (`APPDATA`) も見る。"""
        cases = [
            ("aws", aws.PIN_HINT, aws.IDENTITY_ENV_PREFIXES, aws.IDENTITY_ENV_VARS),
            ("firebase", firebase.PIN_HINT, firebase.IDENTITY_ENV_PREFIXES, firebase.IDENTITY_ENV_VARS),
        ]
        for rule in (cli_config.POSIX, cli_config.WINDOWS, None):
            cases.append(
                (f"gcloud-{rule}", gcloud.PIN_HINT, gcloud.IDENTITY_ENV_PREFIXES, gcloud._identity_env_vars(rule))
            )
        for service, hint, prefixes, names in cases:
            self.assertTrue(prefixes or names, service)
            for prefix in prefixes:
                with self.subTest(service=service, prefix=prefix):
                    self.assertIn(f"{prefix} で始まる環境変数", hint)
            for name in names:
                with self.subTest(service=service, name=name):
                    self.assertIn(name, hint)

    def test_skill_lists_the_causes_the_hint_names(self):
        """project-accounts skill の「固定したのに deny される」が、案内の挙げる 4 つの原因を載せている (v0.37.4)。"""
        skill = (Path(__file__).resolve().parents[3] / "skills" / "project-accounts" / "SKILL.md").read_text(encoding="utf-8")
        start = skill.index("**固定したのに deny される**")
        section = skill[start:start + 2000]
        for cause in ("context option", "前置きの代入", "`AWS_*`", "起動時と違う値", "前段で", "`unset`", "`sudo` の後ろ"):
            with self.subTest(cause=cause):
                self.assertIn(cause, section)

    def test_gh_has_no_pinning_and_still_requires_a_key(self):
        self._write_accounts({"aws": "123456789012"})
        result = dispatch("gh pr create", str(self.project_dir))
        self.assertEqual(_decision(result), "deny")
        self.assertIn('"github" キーがありません', _reason(result))

    def test_no_accounts_file_mentions_pinning(self):
        result = dispatch("aws s3 rm s3://b/x", str(self.project_dir))
        self.assertEqual(_decision(result), "deny")
        reason = _reason(result)
        self.assertIn("未設定です", reason)
        self.assertIn("AWS_PROFILE", reason)

    def test_firebase_use_is_allowed_while_unregistered(self):
        """固定の案内 (`firebase use <x>`) が未登録の deny で止まらない。"""
        self._write_accounts({"github": "me"})
        self.assertIsNone(dispatch("firebase use my-proj", str(self.project_dir)))

    def test_registered_value_is_still_verified_when_pinned(self):
        self._write_accounts({"gcloud": {"account": "want@example.com"}})
        self._env(CLOUDSDK_CORE_ACCOUNT="other@example.com")
        with mock.patch(
            "subprocess.run",
            return_value=mock.Mock(stdout="other@example.com\n", stderr="", returncode=0),
        ):
            result = dispatch("gcloud run deploy", str(self.project_dir))
        self.assertEqual(_decision(result), "deny")
        self.assertIn("CLOUDSDK_CORE_ACCOUNT", _reason(result))


class TestOutsideLaunchRepository(_Base):
    def test_cd_to_another_repo_is_denied_even_when_pinned(self):
        self._write_accounts({"github": "me"})
        self._env(CLOUDSDK_CORE_ACCOUNT="a@example.com")
        result = dispatch(f"cd {self.other_dir} && gcloud run deploy", str(self.project_dir))
        self.assertEqual(_decision(result), "deny")
        reason = _reason(result)
        self.assertIn("起動したリポジトリ", reason)
        self.assertNotIn(str(self.other_dir), reason)

    def test_registered_service_outside_is_denied_without_verifying(self):
        self._write_accounts({"github": "me"})
        with mock.patch("services.github.verify", return_value=None) as v:
            result = dispatch(f"cd {self.other_dir} && gh pr create", str(self.project_dir))
        self.assertEqual(_decision(result), "deny")
        v.assert_not_called()

    def test_bash_cwd_outside_is_denied(self):
        """Bash の作業ディレクトリ自体が外 (hook と Bash の env が食い違う状態)。"""
        self._write_accounts({"github": "me"})
        self._env(CLOUDSDK_CORE_ACCOUNT="a@example.com")
        result = dispatch("gcloud run deploy", str(self.other_dir))
        self.assertEqual(_decision(result), "deny")

    def test_unresolvable_cd_is_denied(self):
        self._write_accounts({"github": "me"})
        self._env(CLOUDSDK_CORE_ACCOUNT="a@example.com")
        result = dispatch('cd "$D" && gcloud run deploy', str(self.project_dir))
        self.assertEqual(_decision(result), "deny")

    def test_subdirectory_of_launch_repo_is_inside(self):
        self._write_accounts({"github": "me"})
        self._env(CLOUDSDK_CORE_ACCOUNT="a@example.com")
        self.assertIsNone(dispatch("cd sub && gcloud run deploy", str(self.project_dir)))
        self.assertIsNone(dispatch("gcloud run deploy", str(self.project_dir / "sub")))

    def test_query_outside_only_warns(self):
        self._write_accounts({"github": "me"})
        with mock.patch("services.github.verify", return_value=None):
            result = dispatch(f"cd {self.other_dir} && gh pr list", str(self.project_dir))
        self.assertNotEqual(_decision(result), "deny")
        self.assertIsNotNone(result)

    def test_outside_without_any_accounts_file(self):
        self._env(CLOUDSDK_CORE_ACCOUNT="a@example.com")
        result = dispatch(f"cd {self.other_dir} && gcloud run deploy", str(self.project_dir))
        self.assertEqual(_decision(result), "deny")
        self.assertIn("起動したリポジトリ", _reason(result))

    def test_readonly_outside_is_not_checked(self):
        self._write_accounts({"github": "me"})
        self.assertIsNone(dispatch(f"cd {self.other_dir} && gh auth status", str(self.project_dir)))


def _record_firebase_use(project_dir: Path) -> None:
    """`firebase use my-proj` の記録を、project_dir を project root として置く (隔離した XDG_CONFIG_HOME の下)。"""
    store = Path(os.environ["XDG_CONFIG_HOME"]) / "configstore"
    store.mkdir(parents=True, exist_ok=True)
    (store / "firebase-tools.json").write_text(
        json.dumps({"activeProjects": {str(project_dir.resolve()): "my-proj"}}),
        encoding="utf-8",
    )


class TestOutsideWithoutAccountsFile(_Base):
    """期待値のファイルが無い世界で、照合の外に出た target と、外で走る target が同じ行に並ぶ形 (v0.36.15 / v0.37.0)。

    判定の規則 (v0.37.0): 照合に残った target か外で走る target に QUERY 以外があれば止め、どちらも QUERY だけなら
    警告で通す。固定や固定の操作で照合の外に出た target は数えない。期待値のファイルがある世界 (その service の
    キーが無い) と同じ。0.36.15 までは、照合に残った target が無い行だけ照合の外に出た target も数え、固定した WRITE と
    外の QUERY の行をファイルの有無だけで deny / 警告に分けていた。
    0.36.14 までは、止める行の文面に外の QUERY の「止めません」が入っていた。文面を判定に揃えた (v0.36.15)。
    """

    _NO_STOP = "実行は止めません"
    _STOP = "起動し直して実行してください"

    def _assert_warns_without_stopping(self, result):
        self.assertIsNotNone(result)
        self.assertNotEqual(_decision(result), "deny")
        context = result["hookSpecificOutput"].get("additionalContext", "")
        self.assertIn("リモート read のみのコマンドなので" + self._NO_STOP, context)
        self.assertNotIn(self._STOP, context)
        return context

    def _assert_denies_with_a_stopping_reason(self, result):
        self.assertIsNotNone(result)
        self.assertEqual(_decision(result), "deny")
        reason = _reason(result)
        # deny の文面に止める文があり、「止めません」の文が無い
        self.assertIn(self._STOP, reason)
        self.assertNotIn(self._NO_STOP, reason)
        return reason

    def test_pinned_write_inside_and_query_outside_warns_like_with_a_file(self):
        """チケットの再現: 固定で照合の外に出た WRITE と、外で走る QUERY。ファイルがある世界と同じく警告だけで通す。

        外の文は止めない側の 1 つだけ (固定で通した WRITE のための止める文を入れない)。
        """
        self._env(CLOUDSDK_CORE_ACCOUNT="a@example.com")
        _record_firebase_use(self.project_dir)
        for command in (
            f"firebase deploy && cd {self.other_dir} && aws s3 ls",
            f"gcloud run deploy && cd {self.other_dir} && aws s3 ls",
            f"cd {self.other_dir} && gh pr list && cd {self.project_dir} && firebase deploy",
            f"firebase deploy && gcloud run deploy && cd {self.other_dir} && aws s3 ls && gh pr list",
        ):
            with self.subTest(command=command):
                context = self._assert_warns_without_stopping(dispatch(command, str(self.project_dir)))
                self.assertEqual(context.count("起動したリポジトリ"), 1)

    def test_pin_action_inside_and_query_outside_warns(self):
        """固定の操作 (`firebase use <x>`) は、固定の無い世界でも照合の外に出る。外の QUERY だけで決める。"""
        result = dispatch(f"firebase use my-proj && cd {self.other_dir} && aws s3 ls", str(self.project_dir))
        self._assert_warns_without_stopping(result)

    def test_unread_outside_form_warns_in_both_worlds(self):
        """外で QUERY の 1 候補と読まれる形 (watch に区切りを引数で渡す) は、ファイルの有無によらず警告で通る。

        README の守らない範囲に書いた形 (実際のシェルでは外で `aws s3 rm` も走る) の、今の扱いを固定する (characterization。
        この形を読むようにしたら書き換える)。固定した WRITE が同じ行にあっても、ファイルの有無で判定が分かれないこと
        を確かめる。0.36.15 は、固定した WRITE が同じ行にあるときだけ、ファイルの無い世界で止めていた (単独の形は
        その世界でも警告で通っていた)。
        """
        self._env(CLOUDSDK_CORE_ACCOUNT="a@example.com")
        _record_firebase_use(self.project_dir)
        outside = f"cd {self.other_dir} && watch aws s3 ls \\; aws s3 rm s3://b/x"
        for accounts in (None, {}):
            if accounts is not None:
                self._write_accounts(accounts)
            for command in (outside, f"firebase deploy && {outside}"):
                with self.subTest(command=command, accounts=accounts):
                    self._assert_warns_without_stopping(dispatch(command, str(self.project_dir)))

    def test_parts_alone_keep_their_decisions(self):
        """部品を単独で実行したときの判定: 固定した WRITE は通し、外の QUERY は警告だけで通す (並べた行と同じ)。"""
        self._env(CLOUDSDK_CORE_ACCOUNT="a@example.com")
        self.assertIsNone(dispatch("gcloud run deploy", str(self.project_dir)))
        self._assert_warns_without_stopping(dispatch(f"cd {self.other_dir} && aws s3 ls", str(self.project_dir)))
        # 照合に残った target (未固定の aws) があり、外も QUERY だけ
        context = self._assert_warns_without_stopping(
            dispatch(f"aws s3 ls && cd {self.other_dir} && gh pr list", str(self.project_dir))
        )
        # 外の文 (止めない側) も警告に入る。未設定の文にも「止めません」があるので、外の文は別に確かめる
        self.assertIn("起動したリポジトリ", context)
        self._assert_warns_without_stopping(
            dispatch(f"cd {self.other_dir} && aws s3 ls && gh pr list", str(self.project_dir))
        )

    def test_write_outside_denies_with_one_stopping_reason(self):
        """外の WRITE と外の QUERY が並ぶ行は、外の文を止める側の 1 つにする (「止めません」を混ぜない)。"""
        self._env(CLOUDSDK_CORE_ACCOUNT="a@example.com")
        for command in (
            f"gcloud run deploy && cd {self.other_dir} && aws s3 rm s3://b/x",
            f"gcloud run deploy && cd {self.other_dir} && aws s3 ls && gh pr create",
            f"gcloud run deploy && cd {self.other_dir} && gh pr create && aws s3 ls",
            f"firebase use my-proj && cd {self.other_dir} && gcloud run deploy",
            f"cd {self.other_dir} && aws s3 ls && gh pr create",
        ):
            with self.subTest(command=command):
                reason = self._assert_denies_with_a_stopping_reason(dispatch(command, str(self.project_dir)))
                self.assertEqual(reason.count("起動したリポジトリ"), 1)

    def test_remaining_target_with_query_outside_denies_without_no_stop_text(self):
        """照合に残った target (未固定の WRITE) で止めるときは、外の QUERY の「止めません」を本文に混ぜない。

        期待値のファイルがある世界と同じく、deny の本文には止める側の外の文だけを入れる (外で走るのが QUERY だけなら
        外の文は入れず、外で WRITE も走るなら止める側の文を 1 つ入れる)。
        """
        for command, outside_texts in (
            (f"gcloud run deploy && cd {self.other_dir} && aws s3 ls", 0),
            (f"gcloud run deploy && cd {self.other_dir} && aws s3 ls && gh pr create", 1),
            (f"kubectl apply -f x && cd {self.other_dir} && aws s3 ls", 0),
            (f"kubectl apply -f x && cd {self.other_dir} && gh pr create && aws s3 ls", 1),
        ):
            with self.subTest(command=command):
                result = dispatch(command, str(self.project_dir))
                self.assertEqual(_decision(result), "deny")
                reason = _reason(result)
                self.assertNotIn(self._NO_STOP, reason)
                self.assertEqual(reason.count("起動したリポジトリ"), outside_texts)
                if outside_texts:
                    self.assertIn(self._STOP, reason)

    def test_query_left_for_matching_and_write_outside_denies(self):
        """照合に残った target が QUERY だけでも、外で WRITE が走るなら止める (リポジトリの名前に依らない)。"""
        result = dispatch(f"aws s3 ls && cd {self.other_dir} && gcloud run deploy", str(self.project_dir))
        self.assertEqual(_decision(result), "deny")
        self.assertIn(self._STOP, _reason(result))

    def test_launch_root_named_like_the_query_text_does_not_relax(self):
        """起動したリポジトリの名前が「リモート read のみ」を含んでも、外の WRITE は止める。

        外の文面には起動したリポジトリのパスが入る。照合に残った target が QUERY だけのとき、0.36.14 は文面の
        部分文字列で外の tier を数えていたので、外の WRITE の文も QUERY に数えて警告だけで通していた。
        """
        project_dir = self.tmp / "repo リモート read のみ x"
        (project_dir / ".git").mkdir(parents=True)
        self._env(CLAUDE_PROJECT_DIR=str(project_dir))
        # 照合に残った target が QUERY だけ (aws は未固定) で、外で WRITE が走る
        result = dispatch(f"aws s3 ls && cd {self.other_dir} && gcloud run deploy", str(project_dir))
        self.assertEqual(_decision(result), "deny")
        self.assertIn(self._STOP, _reason(result))
        # 対照: 外で走るのも QUERY なら、警告だけで通す
        result = dispatch(f"aws s3 ls && cd {self.other_dir} && gh pr list", str(project_dir))
        self.assertIsNotNone(result)
        self.assertNotEqual(_decision(result), "deny")


class _AccountsFileWorldsBase(_Base):
    """期待値のファイルの 4 つの世界を作り、dispatch の判定を (deny / warn / allow, 文面) で返す部品 (v0.37.0)。"""

    _LEFT_WRITE = "aws s3 rm s3://b/inside"
    _WORLDS = ("no-file", "empty", "github-only", "global-empty")

    def setUp(self):
        super().setUp()
        self._env(CLOUDSDK_CORE_ACCOUNT="a@example.com")
        self.home = self.tmp / "home"
        patcher = mock.patch.object(Path, "home", staticmethod(lambda: self.home))
        patcher.start()
        self.addCleanup(patcher.stop)

    def _set_firebase_record(self, on: bool) -> None:
        if on:
            _record_firebase_use(self.project_dir)
            return
        store = Path(os.environ["XDG_CONFIG_HOME"]) / "configstore" / "firebase-tools.json"
        if store.exists():
            store.unlink()

    def _set_world(self, world: str) -> None:
        project_file = self.project_dir / ".claude" / "cloud-account-guard" / "accounts.local.json"
        global_file = self.home / ".claude" / "cloud-account-guard" / "accounts.local.json"
        for path in (project_file, global_file):
            if path.exists():
                path.unlink()
        if world == "empty":
            self._write_accounts({})
        elif world == "github-only":
            self._write_accounts({"github": "me"})
        elif world == "global-empty":
            global_file.parent.mkdir(parents=True, exist_ok=True)
            global_file.write_text("{}", encoding="utf-8")
        # 世界の作り方の確かめ: ファイルが無い世界だけが「未設定」の文になる (ファイルを読めていない世界を、
        # ファイルがある世界として数えない)
        _decision_word, text = self._judge(self._LEFT_WRITE)
        self.assertEqual("accounts.local.json が未設定です" in text, world == "no-file", (world, text))

    def _judge(self, command: str):
        """dispatch の判定を (deny / warn / allow, 文面) で返す。CLI を起動したら FAIL にする。"""
        with mock.patch("subprocess.run", side_effect=AssertionError("CLI を起動しない")):
            try:
                result = dispatch(command, str(self.project_dir))
            except Exception as e:  # noqa: BLE001
                self.fail(f"dispatch が例外を投げた: {e!r}")
        if result is None:
            return "allow", ""
        hook_output = result["hookSpecificOutput"]
        if hook_output.get("permissionDecision") == "deny":
            return "deny", hook_output.get("permissionDecisionReason", "")
        self.assertIn("additionalContext", hook_output)
        return "warn", hook_output["additionalContext"]


class TestOutsideDecisionAcrossAccountsFileWorlds(_AccountsFileWorldsBase):
    """外で走る target のある行の判定は、期待値のファイルの有無で変わらない (v0.37.0)。

    3 つの経路 (ファイルが無く照合に残る target が無い / ファイルが無く照合に残る target がある / ファイルがある) を、
    行の部品の有無の直積で流す。部品は、固定で照合の外に出た WRITE・照合に残る QUERY・照合に残る WRITE・外の QUERY・
    外の WRITE。ファイルがある世界は、空の `{}`・github だけ登録・グローバル既定の空の `{}` (どれも部品の service の
    キーが無い。外の gh は照合せずに外として扱う)。
    期待する判定: 照合に残る WRITE か外の WRITE があれば deny、無くて QUERY (照合に残る / 外) があれば警告、どちらも
    無ければ通す。固定で照合を省いた WRITE は数えない。
    """

    _STOP = "起動し直して実行してください"
    _NO_STOP = "実行は止めません"
    # 固定で照合の外に出る WRITE の種類と、`firebase use` の記録を置くか: CLOUDSDK_CORE_ACCOUNT の固定 /
    # `firebase use` の記録 / 固定の操作 (記録を置かない。置くと記録の固定で照合の外に出て、操作の経路を通らない)
    _PINNED_WRITES = (
        ("gcloud run deploy", False),
        ("firebase deploy", True),
        ("firebase use my-proj", False),
    )
    # 照合に残る (固定の仕組みが無い kubectl / AWS_PROFILE の無い aws)
    _LEFT_QUERY = "kubectl get pods"
    # 外で走る
    _OUTSIDE_QUERIES = ("aws s3 ls", "gh pr list")
    _OUTSIDE_WRITE = "gh pr create"

    def _rows(self):
        """(部品の名前の組, コマンド, 期待する判定, `firebase use` の記録を置くか)。判定は deny / warn / allow。"""
        rows = []
        for pinned_write, record in self._PINNED_WRITES:
            for outside_query in self._OUTSIDE_QUERIES:
                for mask in range(32):
                    has = [bool(mask >> i & 1) for i in range(5)]
                    if not any(has):
                        continue
                    p_w, l_q, l_w, o_q, o_w = has
                    inside = [part for flag, part in (
                        (p_w, pinned_write), (l_q, self._LEFT_QUERY), (l_w, self._LEFT_WRITE),
                    ) if flag]
                    outside = [part for flag, part in (
                        (o_q, outside_query), (o_w, self._OUTSIDE_WRITE),
                    ) if flag]
                    parts = inside + ([f"cd {self.other_dir}"] + outside if outside else [])
                    if l_w or o_w:
                        expected = "deny"
                    elif l_q or o_q:
                        expected = "warn"
                    else:
                        expected = "allow"
                    names = tuple(name for flag, name in zip(has, (
                        f"pinned:{pinned_write}", "left-query", "left-write", f"outside:{outside_query}",
                        "outside-write",
                    )) if flag)
                    rows.append((names, " && ".join(parts), expected, record))
        return rows

    def test_decision_follows_the_rule_in_every_world(self):
        rows = self._rows()
        self.assertEqual(len(rows), 3 * 2 * 31)
        for world in self._WORLDS:
            self._set_world(world)
            for names, command, expected, record in rows:
                with self.subTest(world=world, parts=names):
                    self._set_firebase_record(record)
                    decision, text = self._judge(command)
                    self.assertEqual(decision, expected, command)
                    if decision == "deny":
                        self.assertNotIn(self._NO_STOP, text)
                    elif decision == "warn":
                        self.assertNotIn(self._STOP, text)

    def test_outside_text_follows_the_outside_tiers(self):
        """外の文は、外で WRITE が走れば止める側、QUERY だけなら止めない側を 1 つだけ入れる (どの世界でも)。

        照合に残る WRITE で止める行は、外の文を入れない (外が QUERY だけのとき)。
        """
        cases = (
            # (コマンドの部品, 止める側の外の文の数, 止めない側の外の文の数)
            (["gcloud run deploy", f"cd {self.other_dir}", "aws s3 ls"], 0, 1),
            (["firebase use my-proj", f"cd {self.other_dir}", "gh pr list", "aws s3 ls"], 0, 1),
            (["gcloud run deploy", f"cd {self.other_dir}", "aws s3 ls", "gh pr create"], 1, 0),
            (["kubectl get pods", f"cd {self.other_dir}", "aws s3 ls"], 0, 1),
            (["aws s3 rm s3://b/inside", f"cd {self.other_dir}", "gh pr list"], 0, 0),
        )
        stopping = "起動したリポジトリ"
        for world in self._WORLDS:
            self._set_world(world)
            for parts, stops, no_stops in cases:
                command = " && ".join(parts)
                with self.subTest(world=world, command=command):
                    _decision_word, text = self._judge(command)
                    outside_texts = [
                        block for block in text.split("\n\n") if stopping in block and "の外で実行される" in block
                    ]
                    self.assertEqual(len(outside_texts), stops + no_stops, text)
                    self.assertEqual(sum(self._STOP in block for block in outside_texts), stops, text)
                    self.assertEqual(
                        sum("リモート read のみのコマンドなので実行は止めません" in block for block in outside_texts),
                        no_stops, text,
                    )


class TestDecisionAcrossAccountsFileWorldsByForm(_AccountsFileWorldsBase):
    """行の形ごとに、4 つの世界 (ファイル無し / 空の `{}` / github だけ登録 / グローバル既定の `{}`) の判定が同じ (v0.37.1)。

    `TestOutsideDecisionAcrossAccountsFileWorlds` は部品の直積 (固定した WRITE・照合に残る QUERY と WRITE・外の QUERY と
    WRITE) だけを比べる。ここは、判定の経路が部品の有無ではなく行の形で変わりうる次の形を足す: 行の途中の env の上書き
    (`AWS_PROFILE=x aws ...` / `CLOUDSDK_CORE_ACCOUNT=... gcloud ...`)・`sudo -D <dir>`・短い option を連結した
    `firebase -jP`・複数の service が混ざる行・照合に残る QUERY だけの行と固定だけの行。
    比べるのは判定 (deny / 警告 / 通す) だけで、文面は世界ごとに違ってよい。
    行ごとの期待値は、`firebase use` の記録が無いとき / あるときの 2 通り (記録は firebase だけの固定)。食い違う行は
    見つからなかった (見つかったら、その行は今の判定のまま世界ごとの期待値で固定し、揃えるかは別に決める)。

    比べないもの:
    - `"$readonly"` / `"$mode"`: ファイルが無い世界に書く場所が無い
    - 起動したリポジトリの中の gh (`sudo -D <外> gh ...` を含む): github だけ登録した世界では gh を照合して CLI を
      起動するので、世界の間で比べられない。gh は外で走る行 (`cd <外> && gh ...`) だけに置く
    """

    # (コマンド。`{o}` は外の dir, 記録が無いときの判定, 記録があるときの判定)
    _ROWS = (
        # 行の途中の env の上書き (hook の env の固定を上書きする)
        ("AWS_PROFILE=x aws s3 rm s3://b/k", "deny", "deny"),
        ("AWS_PROFILE=x aws s3 ls", "warn", "warn"),
        ("CLOUDSDK_CORE_ACCOUNT=other@example.com gcloud run deploy", "deny", "deny"),
        ("CLOUDSDK_CORE_ACCOUNT=other@example.com gcloud run services list", "warn", "warn"),
        ("CLOUDSDK_CORE_ACCOUNT=$(echo b) gcloud run deploy", "deny", "deny"),
        ("CLOUDSDK_CORE_ACCOUNT=$(echo b) gcloud run services list", "warn", "warn"),
        ("AWS_PROFILE=x aws s3 ls && gcloud run deploy", "warn", "warn"),
        ("cd {o} && AWS_PROFILE=x aws s3 ls", "warn", "warn"),
        ("cd {o} && gh pr list && AWS_PROFILE=x aws s3 rm s3://b/k", "deny", "deny"),
        ("CLOUDSDK_CORE_ACCOUNT=other@example.com gcloud run deploy && cd {o} && gh pr list", "deny", "deny"),
        # sudo -D <dir> (外の dir と、起動したリポジトリの中の dir)
        ("sudo -D {o} aws s3 rm s3://b/k", "deny", "deny"),
        ("sudo -D {o} aws s3 ls", "warn", "warn"),
        ("sudo -D {o} kubectl get pods", "warn", "warn"),
        ("sudo -D {o} kubectl delete pod x", "deny", "deny"),
        ("sudo -D {o} gcloud run deploy", "deny", "deny"),
        ("sudo -D {o} firebase deploy", "deny", "deny"),
        ("sudo -D sub aws s3 ls", "warn", "warn"),
        ("sudo -D sub aws s3 rm s3://b/k", "deny", "deny"),
        ("sudo -D {o} aws s3 ls && gcloud run deploy", "warn", "warn"),
        ("sudo -D {o} aws s3 ls && kubectl get pods", "warn", "warn"),
        # env を消す sudo (固定の env は sudo の後ろへ届かない。-E か代入で渡すと届く)
        ("sudo gcloud run deploy", "deny", "deny"),
        ("sudo -E gcloud run deploy", "allow", "allow"),
        ("sudo CLOUDSDK_CORE_ACCOUNT=a@example.com gcloud run deploy", "allow", "allow"),
        # 短い option を連結した firebase (`-j` と `-P` の連結。-P は値を取る)
        ("firebase -jP deploy", "deny", "allow"),
        ("firebase -j deploy", "deny", "allow"),
        ("firebase -jP my-proj deploy", "deny", "allow"),
        ("firebase -P my-proj deploy", "deny", "allow"),
        ("firebase -jP my-proj projects:list", "deny", "allow"),
        ("firebase -jP projects:list", "deny", "allow"),
        ("firebase -jP use my-proj", "deny", "allow"),
        ("firebase -P my-proj use other", "allow", "allow"),
        ("firebase -jP deploy && gcloud run deploy", "deny", "allow"),
        ("firebase -jP projects:list && kubectl get pods", "deny", "warn"),
        ("firebase -jP deploy && cd {o} && gh pr list", "deny", "warn"),
        ("firebase -jP deploy && cd {o} && gh pr create", "deny", "deny"),
        ("firebase -jP use my-proj && cd {o} && gh pr list", "deny", "warn"),
        # 外で走る固定済みの service (固定は起動したリポジトリの中だけで効く)
        ("cd {o} && gcloud run deploy", "deny", "deny"),
        ("cd {o} && gcloud run services list", "warn", "warn"),
        ("cd {o} && firebase deploy", "deny", "deny"),
        # 複数の service が混ざる行
        ("kubectl get pods && cd {o} && gh pr list", "warn", "warn"),
        ("kubectl get pods && cd {o} && gh pr create", "deny", "deny"),
        ("kubectl delete pod x && cd {o} && gh pr list", "deny", "deny"),
        ("aws s3 ls && gcloud run services list && cd {o} && gh pr list", "warn", "warn"),
        ("aws s3 rm s3://b/k && gcloud run services list", "deny", "deny"),
        ("gcloud run deploy && cd {o} && gh pr create", "deny", "deny"),
        ("gcloud run deploy && kubectl get pods", "warn", "warn"),
        ("gcloud run deploy && kubectl delete pod x", "deny", "deny"),
        ("gcloud run deploy && firebase deploy", "deny", "allow"),
        ("gcloud run services list && firebase projects:list", "warn", "allow"),
        ("firebase deploy && aws s3 ls", "deny", "warn"),
        ("firebase deploy && kubectl get pods", "deny", "warn"),
        ("firebase deploy && gcloud run deploy && cd {o} && gh pr create", "deny", "deny"),
        ("firebase deploy; aws s3 rm s3://b/k; gcloud run deploy", "deny", "deny"),
        # 照合に残る QUERY だけの行・固定だけの行
        ("kubectl get pods", "warn", "warn"),
        ("aws s3 ls", "warn", "warn"),
        ("gcloud run services list", "allow", "allow"),
        ("gcloud run deploy", "allow", "allow"),
        ("firebase deploy", "deny", "allow"),
        ("firebase projects:list", "warn", "allow"),
    )

    def test_decision_is_the_same_in_every_world(self):
        self.assertEqual(len(self._ROWS), 59)
        for world in self._WORLDS:
            self._set_world(world)
            for template, without_record, with_record in self._ROWS:
                command = template.format(o=self.other_dir)
                for record, expected in ((False, without_record), (True, with_record)):
                    with self.subTest(world=world, command=template, record=record):
                        self._set_firebase_record(record)
                        decision, _text = self._judge(command)
                        self.assertEqual(decision, expected, command)


if __name__ == "__main__":
    unittest.main()


class TestShowPinning(_Base):
    def _show(self) -> str:
        import io

        from scripts import accounts_builder as builder

        out, err = io.StringIO(), io.StringIO()
        with mock.patch.object(builder.SERVICES[0], "get_active_account", return_value=None):
            builder.main(["show"], stdout=out, stderr=err)
        return out.getvalue()

    def test_lists_unregistered_services_with_pin_state(self):
        self._write_accounts({"github": "me"})
        self._env(CLOUDSDK_CORE_ACCOUNT="a@example.com")
        text = self._show()
        self.assertIn("gcloud: [未登録 — ディレクトリ単位で固定済み", text)
        self.assertIn("aws: [未登録・未固定", text)
        self.assertIn("kubectl: [未登録 — 固定の仕組みが無い", text)
        self.assertNotIn("github: [未登録", text)
        self.assertNotIn("a@example.com", text)

    def test_listed_without_accounts_file(self):
        self._env(AWS_PROFILE="prod")
        text = self._show()
        self.assertIn("aws: [未登録 — ディレクトリ単位で固定済み", text)
        self.assertNotIn("prod", text.split("===")[-1])
