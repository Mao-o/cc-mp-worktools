"""v0.36.12: 期待値を登録した service の照合は、env を消す sudo の後ろの CLI を、sudo が消した後の env でも照合する。

0.36.11 までの照合は、env を消す sudo (`-E` / `--preserve-env` (値の無い形) の無い sudo) の後ろの CLI も hook の env
(と sudo の引数の代入) で走り、`sudo aws s3 rm ...` を hook の env の `AWS_PROFILE=dev` で照合していた。実際の sudo は既定で
env を消す (sudoers の env_reset) ので、aws は `AWS_PROFILE` の無い env (既定の profile) で走る。0.36.12 は、hook の env の
照合が通ったときに、sudo の後ろの候補が見る env (`command_parser.sudo_env_candidates` の記録。sudo が残す名前の hook の env の
値 + sudo の引数の代入) で identity の変数を置き換えた env でも照合する (`dispatcher._sudo_verify_envs`)。

`MEASURED` は、env_reset を模した偽の sudo (PATH と HOME だけを残し、`--preserve-env=LIST` の名前と sudo の引数の `NAME=値` を
足す。`-E` / `--preserve-env` は env をそのまま残す。sudo 自体は起動しない) と偽の CLI を PATH の先頭に置いて、bash 3.2
(`/bin/bash`) と `zsh -f` に流したときに、CLI が見た identity の変数の値 (CLI の呼び出しごと。aws は `AWS_PROFILE`、gcloud は
`CLOUDSDK_CORE_ACCOUNT`、gh は `GH_TOKEN`、kubectl は `KUBECONFIG`、firebase は `XDG_CONFIG_HOME`。None は変数が無い)。
起動時の env は `HOOK`。どの形も 2 つのシェルで同じ値だった。
"""
from __future__ import annotations

import contextlib
import io
import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import _testutil  # noqa: F401

from core import auto_switch, budget, command_parser, dispatcher  # noqa: E402
from core.dispatcher import dispatch  # noqa: E402

# 値を読めなかった代入の記録の印 (v0.36.12。直す前の版で属性が無くても、assertion の FAIL として数える)
UNREAD = getattr(command_parser, "SUDO_UNREAD_VALUE", "\0")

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
HOOK = {
    "AWS_PROFILE": "dev",
    "CLOUDSDK_CORE_ACCOUNT": "a@example.com",
    "GH_TOKEN": "tok",
    "KUBECONFIG": "/k/config",
    "XDG_CONFIG_HOME": "/x/config",
}
# service → 照合の結果を決める identity の変数 (偽の verify は、この変数が hook の env の値のときだけ一致を返す)
VAR = {"aws": "AWS_PROFILE", "gcloud": "CLOUDSDK_CORE_ACCOUNT", "github": "GH_TOKEN", "kubectl": "KUBECONFIG",
       "firebase": "XDG_CONFIG_HOME"}
CLI_SERVICE = {"aws": "aws", "gcloud": "gcloud", "gh": "github", "kubectl": "kubectl", "firebase": "firebase"}
ALL_ACCOUNTS = {"aws": "123456789012", "github": "me", "firebase": "proj", "kubectl": "ctx", "gcloud": "p"}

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
    "watch 'sudo aws s3 rm s3://b/k && aws s3 ls'": (('aws', None), ('aws', 'dev')),
    "sudo -s 'aws s3 rm s3://b/k'": (('aws', None),),
    'sudo nohup aws s3 rm s3://b/k': (('aws', None),),
    'nohup sudo aws s3 rm s3://b/k': (('aws', None),),
    'sudo env aws s3 rm s3://b/k': (('aws', None),),
    '$D/sudo aws s3 rm s3://b/k': (('aws', None),),
    '\\sudo aws s3 rm s3://b/k': (('aws', None),),
    'env $D/sudo aws s3 rm s3://b/k': (('aws', None),),
    'X=$(date) sudo aws s3 rm s3://b/k': (('aws', None),),
    'AWS_PROFILE=prod sudo aws s3 rm s3://b/k': (('aws', None),),
    'AWS_PROFILE=$AWS_PROFILE sudo aws s3 rm s3://b/k': (('aws', None),),
    'sudo --preserve-env=OTHER aws s3 rm s3://b/k': (('aws', None),),
    'AWS_PROFILE=prod sudo --preserve-env=OTHER aws s3 rm s3://b/k': (('aws', None),),
    'AWS_PROFILE=dev sudo --preserve-env=OTHER aws s3 rm s3://b/k': (('aws', None),),
    'sudo --preserve-env= aws s3 rm s3://b/k': (('aws', None),),
    'sudo sudo -E aws s3 rm s3://b/k': (('aws', None),),
    'sudo -E sudo aws s3 rm s3://b/k': (('aws', None),),
    "sudo watch 'sudo --preserve-env=AWS_PROFILE aws s3 rm s3://b/k'": (('aws', None),),
    'sudo AWS_PROFILE=prod sudo aws s3 rm s3://b/k': (('aws', None),),
    'sudo cat <<EOF && sudo aws s3 rm s3://b/k\nx\nEOF': (('aws', None),),
    'su\\\ndo aws s3 rm s3://b/k': (('aws', None),),
    'sudo -E aws s3 rm s3://b/k': (('aws', 'dev'),),
    'sudo -nE aws s3 rm s3://b/k': (('aws', 'dev'),),
    'sudo -En aws s3 rm s3://b/k': (('aws', 'dev'),),
    'sudo -u root -E aws s3 rm s3://b/k': (('aws', 'dev'),),
    'sudo --preserve-env aws s3 rm s3://b/k': (('aws', 'dev'),),
    'sudo --preserve-env=AWS_PROFILE aws s3 rm s3://b/k': (('aws', 'dev'),),
    'sudo --preserve-env=OTHER,AWS_PROFILE aws s3 rm s3://b/k': (('aws', 'dev'),),
    'AWS_PROFILE=prod sudo --preserve-env=AWS_PROFILE aws s3 rm s3://b/k': (('aws', 'prod'),),
    'sudo AWS_PROFILE=prod aws s3 rm s3://b/k': (('aws', 'prod'),),
    'sudo AWS_PROFILE=dev aws s3 rm s3://b/k': (('aws', 'dev'),),
    'sudo AWS_PROFILE=$AWS_PROFILE aws s3 rm s3://b/k': (('aws', 'dev'),),
    'sudo env AWS_PROFILE=prod aws s3 rm s3://b/k': (('aws', 'prod'),),
    "sudo AWS_PROFILE=prod watch 'true && aws s3 rm s3://b/k'": (('aws', 'prod'),),
    "sudo watch 'true && AWS_PROFILE=prod aws s3 rm s3://b/k'": (('aws', 'prod'),),
    "AWS_PROFILE=prod watch 'sudo --preserve-env=AWS_PROFILE aws s3 rm s3://b/k'": (('aws', 'prod'),),
    'sudo cat <<EOF && aws s3 rm s3://b/k\nx\nEOF': (('aws', 'dev'),),
    "watch 'sudo true && aws s3 rm s3://b/k'": (('aws', 'dev'),),
    'sudo aws s3 rm s3://b/k; aws s3 rm s3://b/k': (('aws', None), ('aws', 'dev')),
    'aws s3 rm s3://b/k && sudo aws s3 rm s3://b/k': (('aws', 'dev'), ('aws', None)),
    'sudo gcloud run deploy x': (('gcloud', None),),
    'sudo -E gcloud run deploy x': (('gcloud', 'a@example.com'),),
    'sudo --preserve-env=CLOUDSDK_CORE_ACCOUNT gcloud run deploy x': (('gcloud', 'a@example.com'),),
    'sudo CLOUDSDK_CORE_ACCOUNT=b@example.com gcloud run deploy x': (('gcloud', 'b@example.com'),),
    'sudo gh pr create': (('gh', None),),
    'sudo -E gh pr create': (('gh', 'tok'),),
    'sudo GH_TOKEN=other gh pr create': (('gh', 'other'),),
    'sudo --preserve-env=GH_TOKEN gh pr create': (('gh', 'tok'),),
    'sudo kubectl apply -f x.yaml': (('kubectl', None),),
    'sudo -E kubectl apply -f x.yaml': (('kubectl', '/k/config'),),
    'sudo KUBECONFIG=/k/other kubectl apply -f x.yaml': (('kubectl', '/k/other'),),
    'sudo firebase deploy': (('firebase', None),),
    'sudo -E firebase deploy': (('firebase', '/x/config'),),
    'sudo --preserve-env=XDG_CONFIG_HOME firebase deploy': (('firebase', '/x/config'),),
    'aws s3 rm s3://b/k': (('aws', 'dev'),),
    'env AWS_PROFILE=prod aws s3 rm s3://b/k': (('aws', 'prod'),),
    'nohup aws s3 rm s3://b/k': (('aws', 'dev'),),
    "watch 'aws s3 rm s3://b/k'": (('aws', 'dev'),),
    'gcloud run deploy x': (('gcloud', 'a@example.com'),),
    'gh pr create': (('gh', 'tok'),),
    'kubectl apply -f x.yaml': (('kubectl', '/k/config'),),
    'firebase deploy': (('firebase', '/x/config'),),
}


def _is_identity(name: str) -> bool:
    """どれかの service の identity の変数か (`IDENTITY_ENV_VARS` / `IDENTITY_ENV_PREFIXES`)。"""
    from services import ALL

    return any(
        name in svc.IDENTITY_ENV_VARS or (svc.IDENTITY_ENV_PREFIXES and name.startswith(svc.IDENTITY_ENV_PREFIXES))
        for svc in ALL
    )


def _identity_view(seen: dict) -> dict:
    """照合に渡った env を、identity の変数 (と HOME) だけにする (cache の置き場などの差を比べない)。"""
    return {svc: [sorted((k, v) for k, v in e.items() if k == "HOME" or _is_identity(k)) for e in envs]
            for svc, envs in seen.items()}


class _Base(unittest.TestCase):
    """期待値を登録した世界。hook の env は `HOOK`。照合の成功の cache は test ごとに空。"""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.project_dir = self.tmp / "repo"
        (self.project_dir / ".git").mkdir(parents=True)
        self.cache_tmp = self.tmp / "cache"
        self.cache_tmp.mkdir()
        patcher = mock.patch.dict(
            os.environ, dict(HOOK, CLAUDE_PROJECT_DIR=str(self.project_dir), TMPDIR=str(self.cache_tmp))
        )
        patcher.start()
        self.addCleanup(patcher.stop)
        # 外の env の identity の変数 (`HOME` 以外) は外す (照合の回数が外の env で変わらないように。patch.dict が戻す)
        for name in [k for k in os.environ if k != "HOME" and k not in HOOK and _is_identity(k)]:
            del os.environ[name]
        self._write_accounts(ALL_ACCOUNTS)

    def _write_accounts(self, data: dict) -> None:
        d = self.project_dir / ".claude" / "cloud-account-guard"
        d.mkdir(parents=True, exist_ok=True)
        (d / "accounts.local.json").write_text(json.dumps(data), encoding="utf-8")

    def _fresh_cache(self):
        """照合の成功の cache を空にする (前の dispatch の成功で照合が飛ばないように)。"""
        d = Path(tempfile.mkdtemp(dir=self.tmp))
        os.environ["TMPDIR"] = str(d)

    def _dispatch(self, command, verify=None, subprocess_run=None):
        """(判定, 文面, {service: [照合に渡った env]}) を返す。verify は (service, env) → 結果。CLI は起動しない。"""
        seen: dict[str, list[dict]] = {}

        def make(svc):
            def fake(expected, project_dir, env=None, context=None):
                e = dict(os.environ if env is None else env)
                seen.setdefault(svc, []).append(e)
                if verify is not None:
                    return verify(svc, e)
                return None if e.get(VAR[svc]) == HOOK[VAR[svc]] else f"{svc}: 不一致"
            return fake

        patchers = [mock.patch(f"services.{svc}.verify", side_effect=make(svc)) for svc in VAR]
        run = subprocess_run or mock.Mock(side_effect=AssertionError("CLI は起動しない"))
        patchers.append(mock.patch("subprocess.run", run))
        for p in patchers:
            p.start()
        try:
            result = dispatch(command, str(self.project_dir))
        except Exception as e:  # noqa: BLE001
            self.fail(f"例外: {e!r}")
        finally:
            for p in reversed(patchers):
                p.stop()
        if result is None:
            return "allow", "", seen
        out = result["hookSpecificOutput"]
        if "permissionDecision" not in out:
            return "warn", out.get("additionalContext", ""), seen
        return out["permissionDecision"], out.get("permissionDecisionReason", ""), seen


class MeasuredVerifyEnvTests(_Base):
    """照合が、実シェルの sudo の後ろの CLI が見る値で行われる (`MEASURED`)。"""

    def test_the_table_has_both_sides(self):
        runs_hook = [f for f, calls in MEASURED.items() if all(v == HOOK[VAR[CLI_SERVICE[c]]] for c, v in calls)]
        self.assertGreaterEqual(len(runs_hook), 20)
        self.assertGreaterEqual(len(MEASURED) - len(runs_hook), 30)
        for form, calls in MEASURED.items():
            self.assertTrue(calls, form)

    def test_decision_follows_the_env_the_cli_runs_with(self):
        for form, calls in MEASURED.items():
            runs_hook = all(v == HOOK[VAR[CLI_SERVICE[cli]]] for cli, v in calls)
            with self.subTest(form=form):
                self._fresh_cache()
                decision, reason, seen = self._dispatch(form)
                self.assertEqual(decision, "allow" if runs_hook else "deny", reason)
                for cli, value in calls:
                    svc = CLI_SERVICE[cli]
                    values = [e.get(VAR[svc]) for e in seen.get(svc, [])]
                    # CLI が見る値で照合した (先に hook の env の照合が不一致なら、その deny のまま)
                    self.assertTrue(
                        value in values or any(v != HOOK[VAR[svc]] for v in values), (form, values)
                    )


class ReproTests(_Base):
    """チケットの再現: 期待値を登録した aws と、hook の env の `AWS_PROFILE=dev` (期待値に一致する profile)。"""

    def test_sudo_aws_is_verified_with_the_scrubbed_env(self):
        decision, reason, seen = self._dispatch(f"sudo {AWS}")
        self.assertEqual(decision, "deny", reason)
        self.assertEqual([e.get("AWS_PROFILE") for e in seen.get("aws", [])], ["dev", None])
        scrubbed = seen.get("aws", [])[1]
        # identity の変数 (`AWS_*`) は消え、HOME と identity でない変数は残る
        self.assertFalse([k for k in scrubbed if k.startswith("AWS_")], scrubbed)
        self.assertEqual(scrubbed.get("HOME"), os.environ.get("HOME"))
        self.assertEqual(scrubbed.get("PATH"), os.environ.get("PATH"))
        self.assertEqual(scrubbed.get("CLOUDSDK_CORE_ACCOUNT"), "a@example.com")
        self.assertIn(dispatcher._SUDO_VERIFY_NOTE, reason)
        self.assertIn(f"(検出コマンド: {AWS})", reason)

    def test_query_tier_only_warns(self):
        decision, reason, _seen = self._dispatch("sudo aws s3 ls s3://b")
        self.assertEqual(decision, "warn", reason)
        self.assertIn(dispatcher._SUDO_VERIFY_NOTE, reason)

    def test_the_hook_env_verify_comes_first_and_keeps_its_deny(self):
        """hook の env の照合が不一致なら、その deny のまま (sudo の後ろの env では照合しない。旧 deny は残る)。"""
        decision, reason, seen = self._dispatch(
            f"sudo {AWS}", verify=lambda svc, e: "不一致 (hook)" if e.get("AWS_PROFILE") == "dev" else None
        )
        self.assertEqual(decision, "deny", reason)
        self.assertIn("不一致 (hook)", reason)
        self.assertNotIn(dispatcher._SUDO_VERIFY_NOTE, reason)
        self.assertEqual([e.get("AWS_PROFILE") for e in seen.get("aws", [])], ["dev"])

    def test_preserve_env_list_drops_the_prefix_assignment_outside_the_list(self):
        """`--preserve-env=LIST` の前置きの代入は、LIST の外の名前を sudo の後ろの env に渡さない。"""
        cases = {
            f"AWS_PROFILE=dev sudo --preserve-env=OTHER {AWS}": ["dev", None],
            f"AWS_PROFILE=dev sudo --preserve-env=AWS_PROFILE {AWS}": ["dev"],
            f"AWS_PROFILE=prod sudo --preserve-env=OTHER,AWS_PROFILE {AWS}": ["prod"],
        }
        for command, want in cases.items():
            with self.subTest(command=command):
                self._fresh_cache()
                _decision, _reason, seen = self._dispatch(command, verify=lambda svc, e: None)
                self.assertEqual([e.get("AWS_PROFILE") for e in seen.get("aws", [])], want)


class SameEnvTests(_Base):
    """sudo の後ろの env の identity の変数が上の env と同じなら、照合を足さない (0.36.11 と同じ 1 回)。"""

    def test_no_extra_verify(self):
        cases = [
            f"sudo -E {AWS}",
            f"sudo --preserve-env=AWS_PROFILE {AWS}",
            f"sudo AWS_PROFILE=dev {AWS}",
            f"sudo AWS_PROFILE=$AWS_PROFILE {AWS}",
            f"sudo AWS_PROFILE=prod {AWS}",
            AWS,
        ]
        for command in cases:
            with self.subTest(command=command):
                self._fresh_cache()
                _decision, _reason, seen = self._dispatch(command, verify=lambda svc, e: None)
                self.assertEqual(len(seen.get("aws", [])), 1, seen.get("aws", []))

    def test_no_extra_verify_without_identity_env(self):
        """hook の env に `AWS_*` が無ければ、`sudo aws ...` も 1 回 (sudo が消すものが無い)。"""
        for name in [k for k in os.environ if k.startswith("AWS_")]:
            del os.environ[name]  # setUp の patch.dict が戻す
        _decision, _reason, seen = self._dispatch(f"sudo {AWS}", verify=lambda svc, e: None)
        self.assertEqual(len(seen.get("aws", [])), 1, seen.get("aws", []))

    def test_identical_envs_are_verified_once(self):
        """記録が違っても identity の変数が同じ env は 1 回 (段ごとに同じ記録が付く形も)。"""
        command = f"sudo {AWS} && sudo -u root {AWS} && sudo --preserve-env=OTHER aws s3 rm s3://b/j"
        _decision, _reason, seen = self._dispatch(command, verify=lambda svc, e: None)
        self.assertEqual([e.get("AWS_PROFILE") for e in seen.get("aws", [])], ["dev", None])

    def test_every_distinct_env_is_verified(self):
        """identity の変数が違う env はどれも照合する (最初の env だけで止めない)。"""
        command = f"sudo AWS_PROFILE=a {AWS} && sudo AWS_PROFILE=b aws s3 rm s3://b/j"
        # 2 つの候補は前置きの代入が違うので別の target。target ごとに上の env と sudo の後ろの env が同じなので 1 回ずつ
        _d, _r, seen = self._dispatch(command, verify=lambda svc, e: None)
        self.assertEqual(sorted((e.get("AWS_PROFILE") for e in seen.get("aws", [])), key=str), ["a", "b"])
        # 同じ文字列の候補が別の sudo の引数で現れる形は、記録が候補の文字列ごとの和なので、どちらの target も両方の env で
        # 照合する (どちらの env もその文字列のどれかの実行が見る env なので、不一致なら止めてよい)
        self._fresh_cache()
        _d, _r, seen = self._dispatch(f"sudo AWS_PROFILE=a {AWS} && sudo AWS_PROFILE=b {AWS}", verify=lambda svc, e: None)
        self.assertEqual(sorted((e.get("AWS_PROFILE") for e in seen.get("aws", [])), key=str), ["a", "a", "b", "b"])
        # 同じ target の中に、違う env の記録が 2 つある形 (`--preserve-env=` で残す名前が違う)
        os.environ["AWS_REGION"] = "r1"
        command = f"sudo --preserve-env=AWS_PROFILE {AWS} && sudo --preserve-env=AWS_REGION {AWS}"
        self._fresh_cache()

        def second_world_fails(svc, e):
            return "不一致 (region だけ)" if "AWS_REGION" in e and "AWS_PROFILE" not in e else None

        decision, reason, seen = self._dispatch(command, verify=second_world_fails)
        self.assertEqual(decision, "deny", reason)
        self.assertIn("不一致 (region だけ)", reason)
        self.assertEqual(len(seen.get("aws", [])), 3)


class SudoVerifyEnvsUnitTests(unittest.TestCase):
    """`dispatcher._sudo_verify_envs` の env の作り方。"""

    def setUp(self):
        patcher = mock.patch.dict(
            os.environ,
            {"AWS_PROFILE": "dev", "AWS_REGION": "r", "HOME": "/h", "PATH": "/p", "OTHER": "o"},
            clear=True,
        )
        patcher.start()
        self.addCleanup(patcher.stop)
        from services import aws

        self.svc = aws

    def _envs(self, records, inline=None, cands=(("c", "c"),)):
        try:
            return dispatcher._sudo_verify_envs(self.svc, list(cands), inline or {}, records)
        except Exception as e:  # noqa: BLE001
            self.fail(f"例外: {e!r}")

    def test_scrubs_identity_and_keeps_the_rest(self):
        got = self._envs({"c": frozenset({(frozenset(), ())})})
        self.assertEqual(got, [{"HOME": "/h", "PATH": "/p", "OTHER": "o"}])

    def test_kept_names_and_values(self):
        got = self._envs({"c": frozenset({(frozenset({"AWS_REGION", "MISSING"}), (("AWS_PROFILE", "x"),))})})
        self.assertEqual(got, [{"HOME": "/h", "PATH": "/p", "OTHER": "o", "AWS_REGION": "r", "AWS_PROFILE": "x"}])

    def test_values_win_over_kept_names(self):
        got = self._envs({"c": frozenset({(frozenset({"AWS_PROFILE"}), (("AWS_PROFILE", "x"),))})})
        self.assertEqual(len(got), 1)
        self.assertEqual(got[0].get("AWS_PROFILE"), "x")

    def test_home_is_never_scrubbed(self):
        """`HOME` は identity の変数だが消さない (macOS の既定の sudoers は残す。消すと設定を探せない)。"""
        got = self._envs({"c": frozenset({(frozenset(), ())})}, inline={"HOME": "/inline"})
        self.assertEqual(len(got), 1)
        self.assertEqual(got[0].get("HOME"), "/inline")

    def test_inline_identity_is_scrubbed_but_inline_other_is_kept(self):
        got = self._envs({"c": frozenset({(frozenset(), ())})}, inline={"AWS_PROFILE": "p", "X": "1"})
        self.assertEqual(got, [{"HOME": "/h", "PATH": "/p", "OTHER": "o", "X": "1"}])

    def test_same_identity_as_the_base_is_dropped(self):
        self.assertEqual(self._envs({"c": frozenset({(frozenset({"AWS_PROFILE", "AWS_REGION"}), ())})}), [])
        self.assertEqual(self._envs({"c": frozenset({(frozenset({"AWS_REGION"}), (("AWS_PROFILE", "dev"),))})}), [])

    def test_unique_and_ordered(self):
        records = {
            "c": frozenset({(frozenset(), ()), (frozenset({"AWS_REGION"}), ())}),
            "d": frozenset({(frozenset(), ())}),
        }
        got = self._envs(records, cands=(("c", "c"), ("d", "d"), ("e", "e")))
        # 候補の順、候補の中は記録の (残す名前, 代入) の順
        self.assertEqual([e.get("AWS_REGION") for e in got], [None, "r"])

    def test_no_records(self):
        self.assertEqual(self._envs(None), [])
        self.assertEqual(self._envs({}), [])
        self.assertEqual(self._envs({"other": frozenset({(frozenset(), ())})}), [])

    def test_unread_value_keeps_the_upper_env_value(self):
        """値を読めなかった代入の印 (v0.36.12) の名前は、上の env の値のまま (無い名前は無いまま)。ほかは消す。"""
        got = self._envs({"c": frozenset({(frozenset(), (("AWS_PROFILE", UNREAD), ("AWS_CONFIG_FILE", UNREAD)))})})
        self.assertEqual(got, [{"HOME": "/h", "PATH": "/p", "OTHER": "o", "AWS_PROFILE": "dev"}])
        # 行頭の代入 (inline) の値も上の env の値
        got = self._envs({"c": frozenset({(frozenset(), (("AWS_PROFILE", UNREAD),))})}, inline={"AWS_PROFILE": "p"})
        self.assertEqual(got, [{"HOME": "/h", "PATH": "/p", "OTHER": "o", "AWS_PROFILE": "p"}])

    def test_undecidable_records_add_no_env(self):
        """名前も読めない env の引数の印と、残す名前に展開のある `--preserve-env=` の記録は env を作らない (v0.36.12)。"""
        cases = [
            (frozenset(), (("*", UNREAD),)),
            (frozenset(), (("*", UNREAD), ("AWS_PROFILE", "x"))),
            (frozenset({"$K"}), ()),
            (frozenset({"`echo K`"}), ()),
            (frozenset({"OTHER", "$K"}), (("AWS_PROFILE", "x"),)),
        ]
        for record in cases:
            with self.subTest(record=record):
                self.assertEqual(self._envs({"c": frozenset({record})}), [])
        # 対照: 読める名前・印の無い記録は env を作る
        for record in [(frozenset({"OTHER"}), ()), (frozenset(), (("X", UNREAD),)), (frozenset(), (("*", "v"),))]:
            with self.subTest(record=record):
                self.assertEqual(len(self._envs({"c": frozenset({record})})), 1)


class UnreadSudoArgTests(_Base):
    """sudo の後ろの、値を読めない代入は、sudo の無い形と同じく hook の env の値で照合する (v0.36.12)。

    `sudo AWS_PROFILE=$(cat .p) aws ...` の aws は置換の値で走り、hook はその値を決められない (README の守らない範囲の
    「値を読めない代入」)。0.36.12 の初版は、その名前を値の無い env で照合して deny にしていた。sudo の前の値を読めない代入は
    sudo が消すので、CLI は値の無い env で走る (決まる。deny のまま)。
    """

    def _values(self, command):
        self._fresh_cache()
        decision, reason, seen = self._dispatch(command)
        return decision, reason, {svc: [e.get(VAR[svc]) for e in envs] for svc, envs in seen.items()}

    def test_unread_values_behind_sudo_keep_the_hook_value(self):
        cases = {
            f"sudo AWS_PROFILE=$(cat .p) {AWS}": ("aws", ["dev"]),
            f"sudo AWS_PROFILE=$P {AWS}": ("aws", ["dev"]),
            f'sudo AWS_PROFILE="$P" {AWS}': ("aws", ["dev"]),
            f"sudo AWS_PROFILE=`cat .p` {AWS}": ("aws", ["dev"]),
            f"sudo AWS_PROFILE=${{P:-dev}} {AWS}": ("aws", ["dev"]),
            f"sudo -u root AWS_PROFILE=$P {AWS}": ("aws", ["dev"]),
            f"sudo env AWS_PROFILE=$(cat .p) {AWS}": ("aws", ["dev"]),
            f"sudo env $(cat .env) {AWS}": ("aws", ["dev"]),
            f"sudo env `cat .env` {AWS}": ("aws", ["dev"]),
            f"sudo watch 'AWS_PROFILE=$(cat .p) {AWS}'": ("aws", ["dev"]),
            f"sudo watch 'true && AWS_PROFILE=$P {AWS}'": ("aws", ["dev"]),
            f"sudo AWS_PROFILE=$P watch '{AWS}'": ("aws", ["dev"]),
            f"PROFILE=dev; sudo AWS_PROFILE=$PROFILE {AWS}": ("aws", ["dev"]),
            "sudo KUBECONFIG=$K kubectl apply -f x.yaml": ("kubectl", ["/k/config"]),
            "sudo CLOUDSDK_CORE_ACCOUNT=$A gcloud run deploy x": ("gcloud", ["a@example.com"]),
            "sudo XDG_CONFIG_HOME=$X firebase deploy": ("firebase", ["/x/config"]),
            # 同じ段の前の静的な値が勝つ形と、後ろの静的な値が勝つ形 (sudo の無い形と同じ)
            f"sudo AWS_PROFILE=dev AWS_PROFILE=$(cat .p) {AWS}": ("aws", ["dev"]),
            f"sudo AWS_PROFILE=$(cat .p) env AWS_PROFILE=dev {AWS}": ("aws", ["dev"]),
        }
        for command, (svc, want) in cases.items():
            with self.subTest(command=command):
                decision, reason, values = self._values(command)
                self.assertEqual(values.get(svc), want, values)
                self.assertEqual(decision, "allow", reason)

    def test_the_cli_value_is_decided_stays_denied(self):
        """CLI が値の無い env で走ると決まる形は、0.36.12 の初版と同じく値の無い env でも照合して deny。"""
        cases = {
            # sudo の前の値を読めない代入は sudo が消す
            f"AWS_PROFILE=$P sudo {AWS}": ("aws", ["dev", None]),
            f"AWS_PROFILE=$(cat .p) sudo {AWS}": ("aws", ["dev", None]),
            f"AWS_PROFILE=`cat .p` sudo {AWS}": ("aws", ["dev", None]),
            f"env $(cat .env) sudo {AWS}": ("aws", ["dev", None]),
            f"env AWS_PROFILE=$P sudo {AWS}": ("aws", ["dev", None]),
            f"sudo AWS_PROFILE=$(cat .p) sudo {AWS}": ("aws", ["dev", None]),
            f"AWS_PROFILE=$P sudo --preserve-env=OTHER {AWS}": ("aws", ["dev", None]),
            "KUBECONFIG=$K sudo kubectl apply -f x.yaml": ("kubectl", ["/k/config", None]),
            # 値を読めない代入が identity の変数でない
            f"sudo X=$(cat .p) {AWS}": ("aws", ["dev", None]),
            # 同じ文字列の候補が、別の段で値を読めない代入の後ろにある (記録は段ごと)
            f"AWS_PROFILE=$P {AWS}; sudo {AWS}": ("aws", ["dev", None]),
            f"sudo {AWS}; AWS_PROFILE=$P {AWS}": ("aws", ["dev", None]),
        }
        for command, (svc, want) in cases.items():
            with self.subTest(command=command):
                decision, reason, values = self._values(command)
                self.assertEqual(values.get(svc), want, values)
                self.assertEqual(decision, "deny", reason)

    def test_unread_values_before_a_keeping_sudo(self):
        """sudo が残す名前の、sudo の前の値を読めない代入は、CLI に届くが値を決められない (hook の値で照合)。"""
        for command in (f"AWS_PROFILE=$P sudo --preserve-env=AWS_PROFILE {AWS}", f"AWS_PROFILE=$P sudo -E {AWS}"):
            with self.subTest(command=command):
                decision, reason, values = self._values(command)
                self.assertEqual(values.get("aws"), ["dev"], values)
                self.assertEqual(decision, "allow", reason)


class QuotedEnvOperandTests(_Base):
    """env の引数で語全体を引用符で包んだ代入 (`sudo env "PATH=$PATH" aws ...`) は名前を読めるので、sudo が消した後の env の
    照合を外さない (v0.36.14)。名前も読めない `sudo env $(cat .env) aws ...` だけを外す。

    0.36.12 は、名前=値と読めない語 (`$` か backtick を含み、代入の頭で始まらない語) をどれも「名前も読めない」印にしていた
    ので、引用符で包んだだけの `sudo env "PATH=$PATH" aws ...` (sudo の secure_path で CLI が見つからないときの定番) を
    hook の env だけで照合して通していた。実シェルの aws は `AWS_*` の無い env で走る (偽の sudo と偽の CLI で、bash 3.2 と
    zsh -f で同じ)。
    """

    def _values(self, command):
        self._fresh_cache()
        decision, reason, seen = self._dispatch(command)
        return decision, reason, {svc: [e.get(VAR[svc]) for e in envs] for svc, envs in seen.items()}

    def test_readable_name_still_verifies_the_scrubbed_env(self):
        cases = {
            f'sudo env "PATH=$PATH" {AWS}': ("aws", ["dev", None]),
            f"sudo env 'PASS=a$b' {AWS}": ("aws", ["dev", None]),
            f"sudo env $'FOO=1' {AWS}": ("aws", ["dev", None]),
            f'sudo env "FOO=$(cat .p)" {AWS}': ("aws", ["dev", None]),
            f'sudo env "FOO=${{X:-a b}}" {AWS}': ("aws", ["dev", None]),
            f'sudo -u root env "PATH=$(dirname $(which aws)):$PATH" {AWS}': ("aws", ["dev", None]),
            f'sudo env "PATH=$HOME/bin:$PATH" "LD_LIBRARY_PATH=$L" {AWS}': ("aws", ["dev", None]),
            'sudo env "PATH=$PATH" kubectl apply -f x.yaml': ("kubectl", ["/k/config", None]),
            'sudo env "PATH=$PATH" gcloud run deploy x': ("gcloud", ["a@example.com", None]),
            'sudo env "PATH=$PATH" firebase deploy': ("firebase", ["/x/config", None]),
            f'sudo env "PATH=$PATH" AWS_PROFILE=prod {AWS}': ("aws", ["prod"]),
            # 二重引用符の値の中のエスケープした引用符
            f'sudo env "FOO=\\"$X\\"" {AWS}': ("aws", ["dev", None]),
        }
        for command, (svc, want) in cases.items():
            with self.subTest(command=command):
                decision, reason, values = self._values(command)
                self.assertEqual(values.get(svc), want, values)
                self.assertEqual(decision, "deny", reason)

    def test_unreadable_names_and_values_stay_allowed(self):
        """対照: 名前を読めない語と、identity の名前の値を読めない語は、hook の値の照合だけ (直す前と同じ)。"""
        for command in (f"sudo env $(cat .env) {AWS}", f'sudo env "$V" {AWS}', f'sudo env "AWS_PROFILE=$P" {AWS}',
                        f'sudo env "PATH=$PATH" $V {AWS}', f'sudo env $V "PATH=$PATH" {AWS}',
                        # 引用符の後ろに空白なしで展開が続く語 (語全体を包んでいない。`$V` が別の代入に分かれうる)
                        f'sudo env "PATH=$PATH"$V {AWS}', f"sudo env 'A=$x'$V {AWS}",
                        f'sudo env "PATH=$PATH" AWS_PROFILE=$P {AWS}',
                        # 引用符の語の後ろの自己参照の代入は Bash のシェルが起動時の値に展開する (CLI は hook の値で走る)
                        f'sudo env "PATH=$PATH" AWS_PROFILE=$AWS_PROFILE {AWS}',
                        # 二重引用符の中でも語を分ける展開 (bash 3.2 / zsh -f で 2 語になる。後ろの語が別の代入になりうる)
                        f'sudo env "A=${{arr[@]}}" {AWS}', f'sudo env "A=$@" {AWS}', f'sudo env "A=$arr[@]" {AWS}',
                        f'sudo env "A=${{=x}}" {AWS}', f'sudo env "A=${{(s: :)x}}" {AWS}'):
            with self.subTest(command=command):
                decision, reason, values = self._values(command)
                self.assertEqual(values.get("aws"), ["dev"], values)
                self.assertEqual(decision, "allow", reason)


class UnreadPreserveEnvTests(_Base):
    """`--preserve-env=LIST` の名前に展開があれば、残す名前を決められないので照合を足さない (v0.36.12)。"""

    def test_unreadable_list_adds_no_verify(self):
        cases = [
            f"sudo --preserve-env=$K {AWS}",
            f'sudo --preserve-env="$K" {AWS}',
            f"sudo --preserve-env=OTHER,$K {AWS}",
            f"sudo --preserve-env=$K watch '{AWS}'",
            "sudo --preserve-env=$K kubectl apply -f x.yaml",
        ]
        for command in cases:
            with self.subTest(command=command):
                self._fresh_cache()
                decision, reason, seen = self._dispatch(command)
                self.assertEqual(decision, "allow", reason)
                self.assertEqual(sum(len(v) for v in seen.values()), 1, seen)

    def test_readable_list_still_scrubs(self):
        for command in (f"sudo --preserve-env=OTHER {AWS}", f"sudo --preserve-env=OTHER,X {AWS}",
                        f"sudo --preserve-env=$K sudo {AWS}"):
            with self.subTest(command=command):
                self._fresh_cache()
                decision, reason, seen = self._dispatch(command)
                self.assertEqual([e.get("AWS_PROFILE") for e in seen.get("aws", [])], ["dev", None])
                self.assertEqual(decision, "deny", reason)


class SudoGuidanceTests(_Base):
    """sudo の後ろの env の不一致の deny は、従うと同じ deny になる「行頭に付けて」を案内しない (v0.36.12)。"""

    AWS_GUIDE = "AWS アカウント不一致\n切り替え手順 (環境に応じて選択):\n  AWS_PROFILE=dev aws ...  # 行頭インライン指定"
    GH_GUIDE = "GitHub アカウント不一致\n  gh auth switch --hostname github.com --user me"

    def _verify(self, svc, e):
        if e.get(VAR[svc]) == HOOK[VAR[svc]]:
            return None
        return self.AWS_GUIDE if svc == "aws" else self.GH_GUIDE

    def test_no_prefix_note_for_the_scrubbed_env_mismatch(self):
        from services import aws

        decision, reason, _seen = self._dispatch(f"sudo {AWS}", verify=self._verify)
        self.assertEqual(decision, "deny", reason)
        self.assertIn(dispatcher._SUDO_VERIFY_NOTE, reason)
        self.assertNotIn(aws.REMEDIATION_NOTE, reason)
        self.assertNotIn("元のコマンドの行頭に付けて", reason)
        # 案内の前置きの置き場所を書く
        self.assertIn("前置きも sudo の後ろに置きます", reason)
        self.assertIn("sudo の前に置くと sudo が消すので CLI に届きません", reason)

    def test_the_prefix_note_stays_for_other_mismatches(self):
        """対照: hook の env の照合の不一致は、sudo の形でも aws の注記が付く。"""
        from services import aws

        for command in (f"AWS_PROFILE=prod {AWS}", f"sudo AWS_PROFILE=prod {AWS}", f"AWS_PROFILE=prod {AWS} && sudo {AWS}"):
            with self.subTest(command=command):
                self._fresh_cache()
                decision, reason, _seen = self._dispatch(command, verify=self._verify)
                self.assertEqual(decision, "deny", reason)
                self.assertIn(aws.REMEDIATION_NOTE, reason)

    def test_the_standalone_note_stays_for_gh(self):
        decision, reason, _seen = self._dispatch("sudo gh pr create", verify=self._verify)
        self.assertEqual(decision, "deny", reason)
        self.assertIn(dispatcher._SUDO_VERIFY_NOTE, reason)
        self.assertIn(dispatcher._REMEDIATION_STANDALONE_NOTE, reason)

    def test_following_the_note_reaches_the_cli(self):
        """注記が勧める形 (sudo -E / --preserve-env=<名前> / sudo の引数の NAME=値) は通り、sudo の前に置くと同じ deny。"""
        note = dispatcher._SUDO_VERIFY_NOTE
        for template in ("sudo -E", "sudo --preserve-env=<名前>", "sudo NAME=値 <CLI> ..."):
            self.assertIn(template, note)
        followed = [
            f"sudo -E {AWS}",
            f"sudo --preserve-env=<名前> {AWS}".replace("<名前>", "AWS_PROFILE"),
            "sudo NAME=値 <CLI> ...".replace("NAME=値", "AWS_PROFILE=dev").replace("<CLI> ...", AWS),
        ]
        for command in followed:
            with self.subTest(command=command):
                self._fresh_cache()
                decision, reason, _seen = self._dispatch(command, verify=self._verify)
                self.assertEqual(decision, "allow", reason)
        self._fresh_cache()
        decision, reason, _seen = self._dispatch(f"AWS_PROFILE=dev sudo {AWS}", verify=self._verify)
        self.assertEqual(decision, "deny", reason)
        self.assertIn(dispatcher._SUDO_VERIFY_NOTE, reason)


class CacheTests(_Base):
    """sudo の後ろの env がある target は、照合の成功の cache を読まず書かない。"""

    def test_a_cached_success_does_not_pass_sudo(self):
        _d, _r, seen = self._dispatch(AWS, verify=lambda svc, e: None)
        self.assertEqual(len(seen.get("aws", [])), 1)
        # cache に入った (同じコマンドは照合しない)
        _d, _r, seen = self._dispatch(AWS, verify=lambda svc, e: None)
        self.assertEqual(seen.get("aws", []), [])
        # sudo の形は、同じ cache のキーでも照合し直し、sudo の後ろの env の不一致で止める
        decision, reason, seen = self._dispatch(f"sudo {AWS}")
        self.assertEqual(decision, "deny", reason)
        self.assertEqual([e.get("AWS_PROFILE") for e in seen.get("aws", [])], ["dev", None])

    def test_a_sudo_success_is_not_cached(self):
        _d, _r, seen = self._dispatch(f"sudo {AWS}", verify=lambda svc, e: None)
        self.assertEqual(len(seen.get("aws", [])), 2)
        _d, _r, seen = self._dispatch(AWS, verify=lambda svc, e: None)
        self.assertEqual(len(seen.get("aws", [])), 1)


class TraceTests(_Base):
    """debug trace (`CLOUD_ACCOUNT_GUARD_DEBUG=1`) に、sudo の後ろの env の数を service ごとに残す。"""

    def _trace(self, command):
        buf = io.StringIO()
        with mock.patch.dict(os.environ, {"CLOUD_ACCOUNT_GUARD_DEBUG": "1"}), contextlib.redirect_stderr(buf):
            decision, reason, _seen = self._dispatch(command, verify=lambda svc, e: None)
        self.assertEqual(decision, "allow", reason)
        return json.loads(buf.getvalue())

    def test_sudo_verify_count_is_traced(self):
        trace = self._trace(f"sudo {AWS}")
        self.assertEqual(trace.get("sudo_verify"), {"aws": 1})
        self._fresh_cache()
        self.assertNotIn("sudo_verify", self._trace(AWS))


class BudgetTests(_Base):
    def test_budget_is_checked_before_the_sudo_verify(self):
        calls = iter([False, True])
        with mock.patch.object(budget, "expired", side_effect=lambda: next(calls, True)):
            decision, reason, seen = self._dispatch(f"sudo {AWS}", verify=lambda svc, e: None)
        self.assertEqual(decision, "deny", reason)
        self.assertIn("aws", reason)
        self.assertEqual(len(seen.get("aws", [])), 1)
        self.assertNotIn(dispatcher._SUDO_VERIFY_NOTE, reason)


class AutoSwitchTests(_Base):
    """gh の自動切替は hook の env の照合の不一致だけで走る。切り替えた後も sudo の後ろの env で照合する。"""

    def setUp(self):
        super().setUp()
        self._write_accounts({"github": "Mao-o"})
        os.environ["CLOUD_ACCOUNT_GUARD_AUTO_SWITCH"] = "github"

    def _switch_outcome(self, resolved):
        return SimpleNamespace(switched=[("github.com", "work", "Mao-o")] if resolved else [], resolved=resolved,
                               error=None, note="")

    def test_resolved_switch_still_checks_the_scrubbed_env(self):
        with mock.patch.object(dispatcher, "_auto_switch", return_value=self._switch_outcome(True)) as sw, mock.patch.object(
            auto_switch, "notice", return_value="切り替えました"
        ):
            decision, reason, seen = self._dispatch(
                "sudo gh pr create", verify=lambda svc, e: "不一致" if e.get("GH_TOKEN") == "tok" else "不一致 (sudo)"
            )
        self.assertEqual(sw.call_count, 1)
        self.assertEqual(decision, "deny", reason)
        self.assertIn("不一致 (sudo)", reason)
        self.assertIn("切り替えました", reason)
        self.assertEqual([e.get("GH_TOKEN") for e in seen.get("github", [])], ["tok", None])

    def test_resolved_switch_and_a_matching_scrubbed_env_allow(self):
        with mock.patch.object(dispatcher, "_auto_switch", return_value=self._switch_outcome(True)), mock.patch.object(
            auto_switch, "notice", return_value="切り替えました"
        ):
            decision, reason, seen = self._dispatch(
                "sudo gh pr create", verify=lambda svc, e: "不一致" if e.get("GH_TOKEN") == "tok" else None
            )
        self.assertEqual(decision, "warn", reason)
        self.assertIn("切り替えました", reason)
        self.assertEqual([e.get("GH_TOKEN") for e in seen.get("github", [])], ["tok", None])

    def test_no_switch_for_a_scrubbed_env_mismatch(self):
        with mock.patch.object(dispatcher, "_auto_switch") as sw:
            decision, reason, seen = self._dispatch(
                "sudo gh pr create", verify=lambda svc, e: None if e.get("GH_TOKEN") == "tok" else "不一致 (sudo)"
            )
        sw.assert_not_called()
        self.assertEqual(decision, "deny", reason)
        self.assertIn("不一致 (sudo)", reason)


class NonSudoUnchangedTests(_Base):
    """sudo の綴りを含まないコマンドの照合 (verify に渡る env の並び) は変わらない。"""

    def test_verify_calls_without_sudo(self):
        forms = [
            AWS, f"AWS_PROFILE=prod {AWS}", f"env AWS_PROFILE=prod {AWS}", f"nohup {AWS}", f"watch '{AWS}'",
            f"cd sub && {AWS}", "gh pr create && gcloud run deploy x", "kubectl apply -f x.yaml",
            f"X=$(date) {AWS}", f"{AWS} | cat", "firebase deploy --project p",
        ]
        for form in forms:
            with self.subTest(form=form):
                for verify in (lambda svc, e: None, lambda svc, e: "不一致"):
                    self._fresh_cache()
                    decision, reason, seen = self._dispatch(form, verify=verify)
                    new = (decision, reason, _identity_view(seen))
                    self._fresh_cache()
                    with mock.patch.object(dispatcher, "_sudo_verify_envs", return_value=[]):
                        decision, reason, seen = self._dispatch(form, verify=verify)
                    self.assertTrue(seen)
                    self.assertEqual(new, (decision, reason, _identity_view(seen)))


if __name__ == "__main__":
    unittest.main()
