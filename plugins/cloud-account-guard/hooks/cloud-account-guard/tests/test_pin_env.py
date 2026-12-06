"""プロジェクトごとの固定の提案 (`scripts/pin_env.py` と builder の `pin-env`) のテスト。

`pin-env` は読み取り専用 (builder の D16): settings.local.json を含め何も書かない。
期待値は D3 に従い既定で隠し、profile 名・構成名・alias 名だけを出す。
"""
from __future__ import annotations

import io
import json
import os
import re
import shlex
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import _testutil  # noqa: F401

from core import cli_config, shell_word  # noqa: E402
from scripts import accounts_builder as builder  # noqa: E402
from scripts import pin_env  # noqa: E402
from services import aws, firebase, gcloud  # noqa: E402

ACCOUNT = "111122223333"


def _git(cwd: Path, *args: str) -> None:
    _testutil.git(list(args), cwd)


def _init_repo(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    _testutil.init_repo(path)
    _git(path, "commit", "-q", "--allow-empty", "-m", "init")
    return path


_SNIPPET_HEADER = 'settings.local.json の "env" に足す内容 (既存のキーは残す):'


def env_snippet(test: unittest.TestCase, lines: list[str]) -> dict:
    """出力の「env に足す内容」を JSON として読む。読めなければ test を失敗にする。"""
    body = "\n".join(lines[lines.index(_SNIPPET_HEADER) + 1:])
    try:
        return json.loads("{" + body + "}")
    except ValueError as e:
        test.fail(f"env の断片が JSON として読めない ({e}): {body!r}")


class _TmpBase(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: shutil.rmtree(self.tmp, ignore_errors=True))
        self._isolation = _testutil.start_isolation(self.tmp / "isolated")
        self.addCleanup(self._isolation.stop)


class TestPlanAws(_TmpBase):
    def _env(self, text: str) -> dict:
        path = self.tmp / "aws_config"
        path.write_text(text, encoding="utf-8")
        return {"AWS_CONFIG_FILE": str(path)}

    def test_single_profile_is_the_value(self):
        env = self._env(f"[profile dev]\nsso_account_id = {ACCOUNT}\n")
        plan = pin_env.plan_aws(ACCOUNT, env)
        self.assertIsNone(plan.problem)
        self.assertEqual(plan.pins, (pin_env.Pin("AWS_PROFILE", "dev", ("dev",)),))

    def test_several_profiles_leave_the_choice_to_the_user(self):
        env = self._env(
            f"[profile admin]\nsso_account_id = {ACCOUNT}\n"
            f"[profile readonly]\nrole_arn = arn:aws:iam::{ACCOUNT}:role/ro\n"
            "[profile other]\nsso_account_id = 999988887777\n"
        )
        plan = pin_env.plan_aws(ACCOUNT, env)
        (pin,) = plan.pins
        self.assertIsNone(pin.value)
        self.assertEqual(pin.candidates, ("admin", "readonly"))
        self.assertTrue(any("ユーザーに確かめて" in note for note in plan.notes))

    def test_no_profile_is_a_problem_not_a_guess(self):
        env = self._env("[profile other]\nsso_account_id = 999988887777\n")
        plan = pin_env.plan_aws(ACCOUNT, env)
        self.assertEqual(plan.pins, ())
        self.assertIn("見つかりません", plan.problem)

    def test_missing_or_malformed_expected(self):
        self.assertIn("未設定", pin_env.plan_aws(None).problem)
        self.assertIn("文字列", pin_env.plan_aws({"a": ACCOUNT}).problem)


class TestPlanGcloud(_TmpBase):
    def _env(self, configs: dict[str, str]) -> dict:
        base = self.tmp / "gcloud"
        (base / "configurations").mkdir(parents=True)
        for name, body in configs.items():
            (base / "configurations" / f"config_{name}").write_text(body, encoding="utf-8")
        return {"CLOUDSDK_CONFIG": str(base)}

    def test_matching_configuration_is_preferred(self):
        env = self._env(
            {
                "work": "[core]\nproject = p1\naccount = a@example.invalid\n",
                "home": "[core]\nproject = p2\n",
            }
        )
        plan = pin_env.plan_gcloud("p1", env)
        self.assertEqual(
            plan.pins, (pin_env.Pin("CLOUDSDK_ACTIVE_CONFIG_NAME", "work", ("work",)),)
        )

    def test_dict_expected_needs_every_key_to_match(self):
        env = self._env(
            {
                "a": "[core]\nproject = p1\naccount = other@example.invalid\n",
                "b": "[core]\nproject = p1\naccount = me@example.invalid\n",
            }
        )
        plan = pin_env.plan_gcloud({"project": "p1", "account": "me@example.invalid"}, env)
        self.assertEqual(plan.pins[0].value, "b")

    def test_several_matches_leave_the_choice_to_the_user(self):
        env = self._env({"a": "[core]\nproject = p1\n", "b": "[core]\nproject = p1\n"})
        (pin,) = pin_env.plan_gcloud("p1", env).pins
        self.assertIsNone(pin.value)
        self.assertEqual(pin.candidates, ("a", "b"))

    def test_no_match_falls_back_to_core_properties_as_secrets(self):
        env = self._env({"other": "[core]\nproject = zzz\n"})
        plan = pin_env.plan_gcloud({"project": "p1", "account": "me@example.invalid"}, env)
        self.assertEqual(
            plan.pins,
            (
                pin_env.Pin("CLOUDSDK_CORE_PROJECT", "p1", secret=True),
                pin_env.Pin("CLOUDSDK_CORE_ACCOUNT", "me@example.invalid", secret=True),
            ),
        )
        self.assertTrue(any("get-value" in note for note in plan.notes))

    def test_configuration_that_cannot_be_statted_is_skipped(self):
        """stat できない構成ファイル (長すぎる名前を指す symlink など) は、読めない構成と同じく
        候補にしない (v0.19.1)。旧版は存在確認に `Path.is_file()` を使い、Python 3.13 までは
        例外が pin-env の外まで抜けていた。3.14 以降でも再現するため `Path.is_file` を差し替える。
        """
        env = self._env({"work": "[core]\nproject = p1\n"})
        broken = Path(env["CLOUDSDK_CONFIG"]) / "configurations" / "config_broken"
        os.symlink("a" * 300, broken)  # 1 要素が 255 バイトを超える → stat が ENAMETOOLONG
        patcher = _testutil.patch_is_file_like_py313()
        patcher.start()
        self.addCleanup(patcher.stop)
        with self.assertRaises(OSError):  # 前提: 3.13 までの失敗を再現できている
            broken.is_file()
        _testutil.assert_real_is_file_on_this_version(self, broken)
        try:
            plan = pin_env.plan_gcloud("p1", env)
        except OSError as e:
            self.fail(f"stat できない構成で plan_gcloud から {type(e).__name__} が抜けた")
        self.assertEqual(
            plan.pins, (pin_env.Pin("CLOUDSDK_ACTIVE_CONFIG_NAME", "work", ("work",)),)
        )

    def test_project_only_fallback_has_no_account_pin(self):
        env = self._env({})
        plan = pin_env.plan_gcloud("p1", env)
        self.assertEqual([pin.name for pin in plan.pins], ["CLOUDSDK_CORE_PROJECT"])

    def test_malformed_expected(self):
        self.assertIn("未設定", pin_env.plan_gcloud(None).problem)
        self.assertIn("形が不正", pin_env.plan_gcloud(123).problem)
        self.assertIn("形が不正", pin_env.plan_gcloud({"region": "x"}).problem)

    def test_bad_field_is_not_dropped_to_pin_with_the_other(self):
        """truthy で文字列でない値や空白だけの値を、黙って落として残りで固定しない。

        通常の検証 (verify) は同じ期待値を、現在値が残りの項目と一致していても拒否する
        ので、片方だけで固定しても通らない (マージ前レビューの指摘)。構成が一致する経路と、
        CLOUDSDK_CORE_* に落ちる経路の両方で見る。
        """
        account = "me@example.invalid"
        bad = (
            {"project": 123, "account": account},
            {"project": True, "account": account},
            {"project": {"id": "p1"}, "account": account},
            {"project": "   ", "account": account},
            {"project": "p1", "account": [account]},
        )
        with_config = self._env({"me": f"[core]\nproject = p1\naccount = {account}\n"})
        current = {"project": "p1", "account": account}
        for expected in bad:
            with self.subTest(expected=expected):
                for env in (with_config, {"CLOUDSDK_CONFIG": str(self.tmp / "no-gcloud")}):
                    plan = pin_env.plan_gcloud(expected, env)
                    self.assertEqual(plan.pins, ())
                    self.assertIn("形が不正", plan.problem or "")
                self.assertIsNotNone(
                    gcloud._verify_against(expected, {}, lambda key: (current[key], None))
                )

    def test_falsy_fields_are_ignored_as_verify_does(self):
        """None / "" / 0 は、verify と同じく書かれていないものとして扱う。"""
        env = self._env({"me": "[core]\nproject = p1\naccount = me@example.invalid\n"})
        for falsy in (None, "", 0, []):
            with self.subTest(project=falsy):
                plan = pin_env.plan_gcloud({"project": falsy, "account": "me@example.invalid"}, env)
                self.assertEqual(
                    plan.pins, (pin_env.Pin("CLOUDSDK_ACTIVE_CONFIG_NAME", "me", ("me",)),)
                )


class TestPlanFirebase(_TmpBase):
    def _project(self, aliases: dict | None, name: str = "fb") -> str:
        root = self.tmp / name
        root.mkdir()
        (root / "firebase.json").write_text("{}", encoding="utf-8")
        if aliases is not None:
            (root / ".firebaserc").write_text(
                json.dumps({"projects": aliases}), encoding="utf-8"
            )
        return str(root)

    def test_scalar_expected_is_guided_with_the_project_id_not_a_named_target(self):
        """scalar の期待値には、.firebaserc の別名を案内しない。hook の self-remediation は期待値
        そのものの名前しか通さず、現在値がずれていると別名の `firebase use` が deny されて
        行き止まりになる。"""
        project_dir = self._project({"default": "fb-dev", "staging": "fb-stg"})
        plan = pin_env.plan_firebase("fb-stg", project_dir)
        self.assertEqual(plan.command, "firebase use fb-stg")
        self.assertTrue(plan.command_secret)
        self.assertEqual(plan.pins, ())

    def test_without_alias_the_project_id_is_secret(self):
        project_dir = self._project({"default": "fb-dev"})
        plan = pin_env.plan_firebase("fb-other", project_dir)
        self.assertEqual(plan.command, "firebase use fb-other")
        self.assertTrue(plan.command_secret)

    def test_dict_expected_uses_its_aliases(self):
        project_dir = self._project({"prod": "fb-prod", "dev": "fb-dev"})
        plan = pin_env.plan_firebase({"prod": "fb-prod", "dev": "fb-dev"}, project_dir)
        self.assertEqual(plan.command, "firebase use dev")
        self.assertFalse(plan.command_secret)
        self.assertTrue(any("dev, prod" in note for note in plan.notes))

    def test_dict_alias_that_firebaserc_points_elsewhere_is_not_used(self):
        """期待値の alias が `.firebaserc` で別の project を指すなら、alias ではなく
        期待値の project ID で案内する (案内どおりにすると別の project に切り替わり、
        続く検証が deny するため。マージ前レビューの指摘)。"""
        project_dir = self._project({"prod": "wrong-project"})
        plan = pin_env.plan_firebase({"prod": "right-project"}, project_dir)
        self.assertEqual(plan.command, "firebase use right-project")
        self.assertTrue(plan.command_secret)
        self.assertIsNone(plan.problem)
        self.assertTrue(any("解決されない alias は使いません" in note for note in plan.notes))

    def test_dict_alias_missing_from_firebaserc_is_not_used(self):
        """`.firebaserc` に無い alias は project ID として扱われるので、案内しない。"""
        for i, aliases in enumerate((None, {"default": "other-project"})):
            with self.subTest(firebaserc=aliases):
                project_dir = self._project(aliases, name=f"fb{i}")
                plan = pin_env.plan_firebase({"prod": "right-project"}, project_dir)
                self.assertEqual(plan.command, "firebase use right-project")
                self.assertTrue(plan.command_secret)

    def test_dict_uses_only_the_aliases_that_resolve_to_their_project(self):
        project_dir = self._project({"dev": "fb-dev", "prod": "fb-elsewhere", "stg": "fb-stg"})
        plan = pin_env.plan_firebase(
            {"dev": "fb-dev", "prod": "fb-prod", "stg": "fb-stg"}, project_dir
        )
        self.assertEqual(plan.command, "firebase use dev")
        joined = "\n".join(plan.notes)
        self.assertIn("どの alias でも通ります: dev, stg", joined)
        self.assertIn("解決されない alias は使いません", joined)

    def test_project_id_shadowed_by_an_alias_is_not_used(self):
        """project ID と同じ名前の alias が別の project を指すと、`firebase use <ID>` は
        その alias に切り替わる (firebase-tools は alias を先に解決する)。"""
        project_dir = self._project({"fb-prod": "fb-elsewhere"})
        plan = pin_env.plan_firebase("fb-prod", project_dir)
        self.assertIsNone(plan.command)
        self.assertIn("別の project を指している", plan.problem or "")
        plan = pin_env.plan_firebase({"prod": "fb-prod"}, project_dir)
        self.assertIsNone(plan.command)
        self.assertIn("別の project を指す alias と同じ名前", plan.problem or "")

    def test_dict_with_several_project_ids_gives_each_checked_command_as_a_candidate(self):
        """alias が使えず project ID で案内するとき、候補が複数なら名前順の先頭を黙って選ばず、
        確認を通った ID の `firebase use` を全部候補として持つ (`command` は None)。値は既定で
        隠すので注記には ID を出さない。同じ project を指す alias が複数でも候補は 1 つ。"""
        project_dir = self._project(None)
        plan = pin_env.plan_firebase({"dev": "fb-a", "prod": "fb-b"}, project_dir)
        self.assertIsNone(plan.command)
        self.assertEqual(plan.command_candidates, ("firebase use fb-a", "firebase use fb-b"))
        self.assertTrue(plan.command_secret)
        joined = "\n".join(plan.notes)
        self.assertIn("project ID は 2 個あり", joined)
        self.assertIn("どれにするかをユーザーに選んでもらい、選ばれた候補のコマンドをそのまま使ってください", joined)
        self.assertNotIn("名前順", joined)
        self.assertNotIn("fb-a", joined)
        self.assertNotIn("fb-b", joined)
        plan = pin_env.plan_firebase({"dev": "fb-a", "dev2": "fb-a"}, project_dir)
        self.assertEqual(plan.command, "firebase use fb-a")
        self.assertEqual(plan.command_candidates, ())
        self.assertNotIn("個あり", "\n".join(plan.notes))

    def test_candidates_leave_out_ids_that_fail_the_same_checks_as_the_single_command(self):
        """候補の各 ID に、単独の案内と同じ確認 (`_firebase_use_to`: 形と `.firebaserc` の行き先) を
        通す。`.firebaserc` の同名の alias が別の project を指す ID と、`firebase use` に渡せない形の
        ID は候補から外れる (外れた ID は注記にも出ない)。"""
        project_dir = self._project({"mm-shadowed": "evil-project"})
        plan = pin_env.plan_firebase(
            {
                "dev": "aa-dev",
                "prod": "zz-prod",
                "x": "mm-shadowed",
                "y": "-leading-dash",
                "z": "has space",
                "w": "semi;colon",
                "v": "hash#tag",
            },
            project_dir,
        )
        self.assertIsNone(plan.command)
        self.assertEqual(plan.command_candidates, ("firebase use aa-dev", "firebase use zz-prod"))
        joined = "\n".join(plan.notes)
        self.assertIn("project ID は 2 個あり", joined)
        self.assertNotIn("accounts-show", joined)
        self.assertNotIn("mm-shadowed", joined)

    def test_one_surviving_id_after_the_checks_is_a_plain_command(self):
        """確認を通る ID が 1 つに減れば、候補にせず単独のコマンド。"""
        project_dir = self._project({"mm-shadowed": "evil-project"})
        plan = pin_env.plan_firebase({"dev": "aa-dev", "x": "mm-shadowed"}, project_dir)
        self.assertEqual(plan.command, "firebase use aa-dev")
        self.assertEqual(plan.command_candidates, ())
        self.assertNotIn("個あり", "\n".join(plan.notes))

    def test_notes_say_it_is_per_project_root_and_account_is_not_verified(self):
        plan = pin_env.plan_firebase("fb-dev", self._project({"default": "fb-dev"}))
        joined = "\n".join(plan.notes)
        self.assertIn("project root", joined)
        self.assertIn("firebase.json のあるディレクトリ", joined)
        self.assertNotIn("作業ディレクトリごと", joined)
        self.assertIn("firebase login:use <email> でこの project root 用に選べます", joined)
        self.assertNotIn("このディレクトリ用", joined)
        self.assertIn("worktree", joined)
        self.assertIn("VCA は firebase のアカウントは検証しません", joined)

    def test_malformed_expected(self):
        project_dir = self._project(None)
        self.assertIn("未設定", pin_env.plan_firebase(None, project_dir).problem)
        self.assertIn("有効な project", pin_env.plan_firebase({"x": ""}, project_dir).problem)


class TestPinEnvReadsFirebasercLikeFirebaseTools(_TmpBase):
    """firebase-tools と違う内容に読む `.firebaserc` では `firebase use` を案内しない。

    firebase-tools は `.firebaserc` を cjson で読む: ファイル中のすべての U+FEFF を除き、
    `//` / `/* */` のコメントを除いてから JSON.parse する (不正な UTF-8 は置換文字になり、
    `NaN` 等は JSON.parse が拒否して alias 0 件)。cjson はバックスラッシュで終わる文字列の
    直後で文字列の内外を取り違える。厳密な JSON で読むと、どの入力でも案内した
    `firebase use` の行き先の予測が食い違う (マージ前レビューの指摘)。コメントは
    firebase-tools (cjson 0.3.3) で読んだ内容と、そのときの行き先。
    """

    FIREBASERC = (
        # alias 0 件と読み、同名の alias の確認をすり抜ける (right-project -> wrong-project)
        (
            "line comment",
            b'{\n  // aliases\n'
            b'  "projects": {"default": "right-project", "right-project": "wrong-project"}\n}\n',
        ),
        (
            "block comment",
            b'{"projects": {/* aliases */ "default": "right-project",'
            b' "right-project": "wrong-project"}}\n',
        ),
        # U+FEFF を除くと 2 つ目のキーも "prod" になり後勝ち (prod -> wrong-project)
        (
            "U+FEFF in an alias",
            '{"projects": {"prod": "right-project", "pr\ufeffod": "wrong-project"}}\n'.encode(),
        ),
        # 先頭の U+FEFF は json.loads が拒否して alias 0 件 (right-project -> wrong-project)
        (
            "leading U+FEFF",
            '\ufeff{"projects": {"default": "right-project", "right-project": "wrong-project"}}\n'.encode(),
        ),
        # UTF-8 でないバイトは置換文字になるだけ (right-project -> wrong-project)
        (
            "not UTF-8",
            b'{"projects": {"default": "right-project", "right-project": "wrong-project"},'
            b' "note": "\xff"}\n',
        ),
        # json.loads は NaN を読むが JSON.parse は拒否して alias 0 件
        # (other-project は project ID として扱われる)
        ("NaN", b'{"projects": {"other-project": "right-project"}, "x": NaN}\n'),
        # `\\` で終わる文字列の後の `//` をコメントと読み、残りが読めず alias 0 件
        (
            "// in a string",
            b'{"note": "a\\\\", "x": "//", "projects": {"other-project": "right-project"}}\n',
        ),
        # 同じく `/*` から `*/` までを除き、後ろの "projects" が消える (prod -> wrong-project)
        (
            "/* in a string",
            b'{"note": "a\\\\", "projects": {"prod": "wrong-project"}, "x": "/*",'
            b' "projects": {"prod": "right-project"}, "y": "*/"}\n',
        ),
    )

    NOT_PINNED = ".firebaserc を firebase-tools と同じ内容に読めると確かめられません"

    def _project(self, data: bytes, name: str) -> str:
        root = self.tmp / name
        root.mkdir()
        (root / "firebase.json").write_text("{}", encoding="utf-8")
        (root / ".firebaserc").write_bytes(data)
        return str(root)

    def test_firebase_use_is_not_guided(self):
        for i, (label, data) in enumerate(self.FIREBASERC):
            root = self._project(data, f"fb{i}")
            for expected in ("right-project", {"prod": "right-project"}):
                with self.subTest(firebaserc=label, expected=expected):
                    plan = pin_env.plan_firebase(expected, root)
                    self.assertIsNone(plan.command, plan)
                    self.assertIn(self.NOT_PINNED, plan.problem or "")

    def test_alias_values_that_are_not_strings_are_not_guided(self):
        """firebase-tools の resolveAlias は `projects[alias] || alias` なので、真になる文字列でない
        値 (配列・数値・true・オブジェクト) も alias の行き先に使う。このモジュールは文字列の値
        だけを alias と読むので、`firebase use right-project` は firebase-tools では alias
        right-project (→ 配列など) を選んでしまう (マージ前レビューの指摘)。"""
        for i, value in enumerate((["wrong-project"], 123, True, {"a": 1})):
            text = json.dumps({"projects": {"right-project": value, "other": "x"}})
            root = self._project(text.encode(), f"fb{i}")
            for expected in ("right-project", {"x": "right-project"}):
                with self.subTest(value=value, expected=expected):
                    plan = pin_env.plan_firebase(expected, root)
                    self.assertIsNone(plan.command, plan)
                    self.assertIn(self.NOT_PINNED, plan.problem or "")

    def test_projects_key_that_is_not_an_object_is_not_guided(self):
        """`projects` がオブジェクトでない (null・配列・文字列) と、firebase-tools は添字で引く
        (配列の "0" など) か読めずに失敗し、このモジュールは alias 0 件と読む。"""
        for i, projects in enumerate((None, ["wrong-project"], "wrong-project")):
            root = self._project(json.dumps({"projects": projects}).encode(), f"fb{i}")
            for expected in ("right-project", {"x": "right-project"}):
                with self.subTest(projects=projects, expected=expected):
                    plan = pin_env.plan_firebase(expected, root)
                    self.assertIsNone(plan.command, plan)
                    self.assertIn(self.NOT_PINNED, plan.problem or "")

    def test_firebaserc_without_projects_is_still_guided(self):
        """`projects` の無い .firebaserc (hosting の targets だけ等) は、`projects` の形の判定の
        対象外で、案内が出る (判定が `projects` を無条件に引くと KeyError で落ちる。マージ前
        レビューの指摘)。"""
        text = json.dumps({"targets": {"right-project": {"hosting": {"main": ["site"]}}}})
        root = self._project(text.encode(), "targets")
        for expected in ("right-project", {"prod": "right-project"}):
            with self.subTest(expected=expected):
                try:
                    plan = pin_env.plan_firebase(expected, root)
                except Exception as e:  # noqa: BLE001
                    self.fail(f"projects の無い .firebaserc で pin-env が落ちた: {type(e).__name__}")
                self.assertEqual(plan.command, "firebase use right-project", plan)

    def test_deeply_nested_firebaserc_is_a_problem_not_a_traceback(self):
        """厳密な JSON の判定 (`json.loads`) が入れ子の深さで RecursionError を出しても、pin-env は
        落ちずに「固定できません」を返す。"""
        text = '{"projects": {"prod": "p"}, "x": ' + "[" * 100000 + "]" * 100000 + "}"
        root = self._project(text.encode(), "deep")
        try:
            plan = pin_env.plan_firebase({"prod": "p"}, root)
        except RecursionError:
            self.fail("深い入れ子の .firebaserc で pin-env が RecursionError のまま落ちた")
        self.assertIsNone(plan.command)
        self.assertIn(self.NOT_PINNED, plan.problem or "")

    def test_strict_json_with_a_url_is_not_guided_either(self):
        """判定は保守的で、文字列の中の `//` (URL) だけでも案内しない。firebase-tools とは同じ
        内容に読めるファイルだが、cjson のコメントの除去を再現しない代償として受け入れた。
        理由の文はこの場合も事実どおり (「厳密な JSON に直せば案内できる」とは言わない)。"""
        text = json.dumps(
            {"projects": {"prod": "right-project"}, "docs": "https://example.com/firebase"}
        )
        root = self._project(text.encode(), "url")
        for expected in ("right-project", {"prod": "right-project"}):
            with self.subTest(expected=expected):
                plan = pin_env.plan_firebase(expected, root)
                self.assertIsNone(plan.command, plan)
                self.assertIn(self.NOT_PINNED, plan.problem or "")
                self.assertIn("文字列の中の URL なども含む", plan.problem or "")
                self.assertNotIn("厳密な JSON に直す", plan.problem or "")


class TestFirebaseCommandIsShellSafe(_TmpBase):
    """`firebase use <x>` の x がシェルの構文や option として走らないこと。

    出したコマンドは skill の手順で Claude がそのまま実行する。x は期待値
    (accounts.local.json) の alias / project ID か、リポジトリの `.firebaserc` の
    alias (clone しただけのリポジトリでも中身を決められる) から来る
    (マージ前レビューの指摘)。
    """

    # 修正後はどれもコマンドに出ない。strip() で無害になる形 (末尾の改行だけ) は
    # 別のテストで alias (strip しない経路) として見る。
    HOSTILE = (
        "x; touch pwned",
        "$(touch pwned)",
        "`touch pwned`",
        "a b",
        "dev\nrm -rf ~",
        "it's",
        '"q"',
        "a|b",
        "a&b",
        "a>b",
        "-P",
        "--project=other",
        ".hidden",
        "_x",
        "ｄｅｖ",
    )
    PLAIN = ("dev", "fb-prod.v2", "A_1")

    def setUp(self):
        super().setUp()
        self.root = self.tmp / "fb"
        self.root.mkdir()
        (self.root / "firebase.json").write_text("{}", encoding="utf-8")

    def _firebaserc(self, aliases: dict) -> None:
        (self.root / ".firebaserc").write_text(
            json.dumps({"projects": aliases}), encoding="utf-8"
        )

    def _assert_one_plain_argument(self, plan) -> None:
        if plan.command is None:
            return
        try:
            parts = shlex.split(plan.command)
        except ValueError:
            self.fail(f"シェルとして閉じていないコマンドを出した: {plan.command!r}")
        self.assertEqual(len(parts), 3, f"引数が 1 つではない: {plan.command!r}")
        self.assertEqual(parts[:2], ["firebase", "use"])
        self.assertRegex(parts[2], r"\A[A-Za-z0-9][A-Za-z0-9._-]*\Z")
        self.assertEqual(plan.command, f"firebase use {parts[2]}")

    def test_every_emitted_command_has_one_plain_argument(self):
        """3 つの経路 (dict の alias / `.firebaserc` の alias / scalar の project) すべて。"""
        for value in self.HOSTILE + self.PLAIN:
            (self.root / ".firebaserc").unlink(missing_ok=True)
            plans = {
                "dict alias": pin_env.plan_firebase({value: "fb-x"}, str(self.root)),
                "scalar project": pin_env.plan_firebase(value, str(self.root)),
            }
            self._firebaserc({value: "fb-rc"})
            plans[".firebaserc alias"] = pin_env.plan_firebase("fb-rc", str(self.root))
            for label, plan in plans.items():
                with self.subTest(path=label, value=value):
                    self._assert_one_plain_argument(plan)
                    if value in self.PLAIN:
                        self.assertIsNotNone(plan.command, plan.problem)

    def test_dict_alias_that_is_not_a_plain_name_falls_back_to_the_project_id(self):
        """渡せない alias は使わず、期待値の project ID で案内する (`.firebaserc` に同じ
        alias があっても)。0.17.0 は「固定できません」だった (alias だけを見ていたため)。"""
        for alias in self.HOSTILE + ("dev\n",):
            with self.subTest(alias=alias):
                self._firebaserc({alias: "fb-prod"})
                plan = pin_env.plan_firebase({alias: "fb-prod"}, str(self.root))
                self.assertEqual(plan.command, "firebase use fb-prod")
                self.assertTrue(plan.command_secret)
                self.assertNotIn(alias, "\n".join(plan.notes))

    def test_dict_with_no_usable_alias_or_project_id_is_a_problem(self):
        for alias in self.HOSTILE:
            with self.subTest(alias=alias):
                plan = pin_env.plan_firebase({alias: "$(touch pwned)"}, str(self.root))
                self.assertIsNone(plan.command)
                self.assertIn("切り替えられる形になりません", plan.problem or "")

    def test_dict_uses_the_plain_aliases_and_lists_only_them(self):
        expected = {"-P": "fb-a", "$(touch pwned)": "fb-b", "dev": "fb-dev", "prod": "fb-prod"}
        self._firebaserc(expected)
        plan = pin_env.plan_firebase(expected, str(self.root))
        self.assertEqual(plan.command, "firebase use dev")
        joined = "\n".join(plan.notes)
        self.assertIn("どの alias でも通ります: dev, prod", joined)
        self.assertNotIn("pwned", joined)
        self.assertIn("除きました", joined)

    def test_firebaserc_alias_that_is_not_a_plain_name_is_not_used(self):
        """scalar の期待値は、リポジトリの `.firebaserc` の別名を案内に使わない (project ID を出す)。"""
        for projects in (
            {"$(touch pwned)": "fb-stg", "-P": "fb-stg"},
            {"-x": "fb-stg", "staging": "fb-stg"},
        ):
            with self.subTest(projects=projects):
                self._firebaserc(projects)
                plan = pin_env.plan_firebase("fb-stg", str(self.root))
                self.assertEqual(plan.command, "firebase use fb-stg")
                self.assertTrue(plan.command_secret)

    def test_project_id_that_is_not_a_plain_name_is_a_problem(self):
        for project in self.HOSTILE:
            with self.subTest(project=project):
                plan = pin_env.plan_firebase(project, str(self.root))
                self.assertIsNone(plan.command)
                self.assertIn("渡せない文字", plan.problem or "")

    def test_quoting_still_holds_if_the_name_rule_is_loosened(self):
        """許容形の検証とクォートは二重化: 検証を緩めても、シェルの構文は 1 引数に収まる。"""
        loose = re.compile(r".+", re.DOTALL)
        self._firebaserc({"x; touch pwned": "fb-x"})
        with mock.patch.object(pin_env, "_FIREBASE_TARGET_RE", loose):
            plan = pin_env.plan_firebase({"x; touch pwned": "fb-x"}, str(self.root))
        self.assertEqual(shlex.split(plan.command), ["firebase", "use", "x; touch pwned"])


class TestPaddedExpectedIsNotPinned(_TmpBase):
    """前後に空白のある期待値は「固定できません」にする。

    通常の検証は CLI が出した (前後の空白を除いた) 現在値と期待値を完全一致で照合する
    ので、前後に空白のある期待値はどの現在値とも一致しない。0.17.0 の pin-env は空白を
    除いた値で構成を照合・固定を案内していたので、案内どおりに固定しても deny が続いた
    (マージ前レビューの指摘)。各ケースで、通常の検証が実際に deny することも見る。
    """

    @staticmethod
    def _run(stdout: str):
        return mock.patch(
            "subprocess.run",
            return_value=SimpleNamespace(stdout=stdout, stderr="", returncode=0),
        )

    def test_gcloud(self):
        config_dir = self.tmp / "gcloud"
        (config_dir / "configurations").mkdir(parents=True)
        (config_dir / "configurations" / "config_work").write_text(
            "[core]\nproject = my-project\naccount = me@example.invalid\n", encoding="utf-8"
        )
        current = {"project": "my-project", "account": "me@example.invalid"}
        for expected in (
            " my-project ",
            "my-project\n",
            "\tmy-project",
            {"project": " my-project "},
            {"project": "my-project", "account": "me@example.invalid "},
        ):
            with self.subTest(expected=expected):
                for config in (config_dir, self.tmp / "no-gcloud"):
                    plan = pin_env.plan_gcloud(expected, {"CLOUDSDK_CONFIG": str(config)})
                    self.assertEqual(plan.pins, ())
                    self.assertIn("前後に空白", plan.problem or "")
                self.assertIsNone(gcloud.pin_fields(expected))
                self.assertIsNotNone(
                    gcloud._verify_against(expected, {}, lambda key: (current[key], None))
                )

    def test_aws(self):
        aws_config = self.tmp / "aws_config"
        aws_config.write_text(f"[profile dev]\nsso_account_id = {ACCOUNT}\n", encoding="utf-8")
        env = {"AWS_CONFIG_FILE": str(aws_config)}
        for expected in (f" {ACCOUNT} ", f"{ACCOUNT}\n", f"\t{ACCOUNT}"):
            with self.subTest(expected=expected):
                plan = pin_env.plan_aws(expected, env)
                self.assertEqual(plan.pins, ())
                self.assertIn("前後に空白", plan.problem or "")
                with self._run(f"{ACCOUNT}\n"):
                    self.assertIsNotNone(aws.verify(expected, str(self.tmp), env))

    def test_firebase(self):
        root = self.tmp / "fb"
        root.mkdir()
        (root / "firebase.json").write_text("{}", encoding="utf-8")
        (root / ".firebaserc").write_text(
            json.dumps({"projects": {"prod": "fb-prod"}}), encoding="utf-8"
        )
        for expected in (" fb-prod ", "fb-prod\n", {"prod": " fb-prod "}, {"prod": "fb-prod\t"}):
            with self.subTest(expected=expected):
                plan = pin_env.plan_firebase(expected, str(root))
                self.assertIsNone(plan.command)
                self.assertIn("前後に空白", plan.problem or "")
                with self._run("fb-prod\n"):
                    self.assertIsNotNone(firebase.verify(expected, str(root)))

    def test_firebase_dict_keeps_the_exact_entries(self):
        root = self.tmp / "fb"
        root.mkdir()
        (root / "firebase.json").write_text("{}", encoding="utf-8")
        (root / ".firebaserc").write_text(
            json.dumps({"projects": {"prod": "fb-prod", "dev": "fb-dev"}}), encoding="utf-8"
        )
        plan = pin_env.plan_firebase({"prod": "fb-prod", "dev": " fb-dev "}, str(root))
        self.assertEqual(plan.command, "firebase use prod")
        self.assertTrue(any("前後に空白のある project ID" in note for note in plan.notes))


class TestSettingsLocalTarget(_TmpBase):
    def test_repository_root(self):
        repo = _init_repo(self.tmp / "repo")
        path, note = pin_env.settings_local_target(str(repo))
        self.assertEqual(path.resolve(), (repo / ".claude" / "settings.local.json").resolve())
        self.assertIn("リポジトリのルート", note)

    def test_subdirectory_uses_the_root(self):
        repo = _init_repo(self.tmp / "repo")
        sub = repo / "pkg" / "deep"
        sub.mkdir(parents=True)
        path, _note = pin_env.settings_local_target(str(sub))
        self.assertEqual(path.resolve(), (repo / ".claude" / "settings.local.json").resolve())

    def test_worktree_uses_the_main_checkout(self):
        repo = _init_repo(self.tmp / "repo")
        worktree = self.tmp / "wt"
        _git(repo, "worktree", "add", "-q", str(worktree), "-b", "wt")
        path, note = pin_env.settings_local_target(str(worktree))
        self.assertEqual(path.resolve(), (repo / ".claude" / "settings.local.json").resolve())
        self.assertIn("main checkout", note)

    def test_outside_git_is_not_guessed(self):
        plain = self.tmp / "plain"
        plain.mkdir()
        path, note = pin_env.settings_local_target(str(plain))
        self.assertIsNone(path)
        self.assertIn("git リポジトリの外", note)

    def test_path_with_unicode_line_separators_is_not_split_into_extra_lines(self):
        # `str.splitlines()` は U+2028 や `\x1c` でも行を割る。git の出力はこれらを含むパスを
        # 1 行で返すので、割ると行数が 2 でなくなり「git リポジトリの外」と誤報告される。
        for label, name in (("U+2028", "repo\u2028x"), ("0x1c", "repo\x1cx")):
            with self.subTest(separator=label):
                repo = _init_repo(self.tmp / name)
                path, note = pin_env.settings_local_target(str(repo))
                self.assertIsNotNone(path, note)
                self.assertEqual(
                    path.resolve(), (repo / ".claude" / "settings.local.json").resolve()
                )
                self.assertNotIn("git リポジトリの外", note)

    def test_outer_git_redirect_env_does_not_move_the_target(self):
        """外側が別の repo を指す GIT_DIR などを export していても、project_dir の repo で決める (v0.26.1)。

        `_testutil` はモジュールの読み込み時に GIT_DIR などを外すので、env はここで明示して入れる。
        """
        repo = _init_repo(self.tmp / "repo")
        worktree = self.tmp / "wt"
        _git(repo, "worktree", "add", "-q", str(worktree), "-b", "wt")
        plain = self.tmp / "plain"
        plain.mkdir()
        other = _init_repo(self.tmp / "other")
        outer = {
            "GIT_DIR": str(other / ".git"),
            "GIT_WORK_TREE": str(other),
            "GIT_INDEX_FILE": str(other / ".git" / "index"),
            "GIT_COMMON_DIR": str(other / ".git"),
        }
        expected_file = (repo / ".claude" / "settings.local.json").resolve()
        # GIT_INDEX_FILE は rev-parse の出力を変えないので subTest にしない。
        # 外していることは test_paths の TestGitEnv で固定。末尾の全部入りのケースには含める。
        for name in ("GIT_DIR", "GIT_WORK_TREE", "GIT_COMMON_DIR"):
            env = {name: outer[name]}
            if name == "GIT_WORK_TREE":
                env["GIT_DIR"] = outer["GIT_DIR"]  # GIT_WORK_TREE は GIT_DIR と組で効く
            with self.subTest(env=sorted(env)), mock.patch.dict(os.environ, env):
                path, note = pin_env.settings_local_target(str(repo))
                self.assertIsNotNone(path, note)
                self.assertEqual(path.resolve(), expected_file)
                self.assertNotIn("main checkout", note)
                path, note = pin_env.settings_local_target(str(worktree))
                self.assertIsNotNone(path, note)
                self.assertEqual(path.resolve(), expected_file)
                self.assertIn("main checkout", note)
                path, note = pin_env.settings_local_target(str(plain))
                self.assertIsNone(path, "git の外なのに外側の repo のルートを書き込み先にした")
                self.assertIn("git リポジトリの外", note)
        with mock.patch.dict(os.environ, outer):
            path, _note = pin_env.settings_local_target(str(repo))
        self.assertEqual(path.resolve(), expected_file)

    def test_repository_at_home_is_not_guessed(self):
        repo = _init_repo(self.tmp / "home-repo")
        with mock.patch.object(Path, "home", staticmethod(lambda: repo)):
            path, note = pin_env.settings_local_target(str(repo))
        self.assertIsNone(path)
        self.assertIn("ホームディレクトリ", note)


class TestSettingsEnv(_TmpBase):
    def test_missing_file_is_empty(self):
        self.assertEqual(pin_env.settings_env(self.tmp / "none.json"), ({}, None))
        self.assertEqual(pin_env.settings_env(None), ({}, None))

    def test_reads_only_string_env_values(self):
        path = self.tmp / "s.json"
        path.write_text(
            json.dumps({"permissions": {"allow": []}, "env": {"AWS_PROFILE": "dev", "N": 1}}),
            encoding="utf-8",
        )
        self.assertEqual(pin_env.settings_env(path), ({"AWS_PROFILE": "dev"}, None))

    def test_broken_file_is_reported(self):
        path = self.tmp / "s.json"
        path.write_text("{not json", encoding="utf-8")
        env, problem = pin_env.settings_env(path)
        self.assertEqual(env, {})
        self.assertIn("JSON", problem)
        path.write_text(json.dumps({"env": ["x"]}), encoding="utf-8")
        self.assertIn('"env"', pin_env.settings_env(path)[1])

    def test_unreadable_file_is_reported_not_raised(self):
        """UTF-8 でない・入れ子が深い・桁の多すぎる整数のファイルは、壊れた JSON と同じ報告に
        する (0.21.1。旧版は RecursionError が pin-env の外まで抜けて traceback だった)。"""
        path = self.tmp / "s.json"
        cases = {
            "not UTF-8": b'{"env": {"AWS_PROFILE": "\xff"}}',
            "too deep": b'{"env": {}, "pad": ' + b"[" * 100000 + b"]" * 100000 + b"}",
        }
        # 整数の桁数に上限のある Python (3.11+) でだけ ValueError になる
        if 0 < getattr(sys, "get_int_max_str_digits", lambda: 0)() < 5000:
            cases["too many digits"] = b'{"env": {"AWS_PROFILE": ' + b"1" * 5000 + b"}}"
        for name, data in cases.items():
            with self.subTest(name):
                path.write_bytes(data)
                try:
                    env, problem = pin_env.settings_env(path)
                except (ValueError, RecursionError) as e:
                    self.fail(f"settings_env が例外を投げた: {e!r}")
                self.assertEqual(env, {})
                self.assertIn("JSON として読めません", problem or "")

    def test_unstattable_path_is_reported_not_raised(self):
        """stat できないパス (長すぎる名前を指す symlink) は、無いものではなく読めないファイル
        として報告する。`Path.is_file()` は Python 3.13 までは例外 (traceback)、3.14 からは False
        (「無い」と区別できない) になる。どちらの版の挙動でも同じ結果になる。"""
        path = self.tmp / "s.json"
        os.symlink("a" * 300, path)
        for emulate in (False, True):
            with self.subTest(emulate_py313_is_file=emulate):
                patcher = _testutil.patch_is_file_like_py313() if emulate else mock.patch.dict(os.environ)
                with patcher:
                    try:
                        env, problem = pin_env.settings_env(path)
                    except OSError as e:
                        self.fail(f"settings_env が例外を投げた: {e!r}")
                self.assertEqual(env, {})
                self.assertIn("状態を確かめられません", problem or "")

    def test_non_object_top_level_is_reported(self):
        """`[]` などは JSON として読めても、env を足せるオブジェクトが無い (マージ前レビューの指摘)。"""
        path = self.tmp / "s.json"
        for text in ("[]", '"x"', "1", "null", "true", '[{"env": {"AWS_PROFILE": "dev"}}]'):
            with self.subTest(text=text):
                path.write_text(text, encoding="utf-8")
                env, problem = pin_env.settings_env(path)
                self.assertEqual(env, {})
                self.assertIn("最上位がオブジェクトではありません", problem or "")


class TestRender(unittest.TestCase):
    PLANS = [
        pin_env.Plan("aws", pins=(pin_env.Pin("AWS_PROFILE", None, ("a", "b")),)),
        pin_env.Plan(
            "gcloud",
            pins=(pin_env.Pin("CLOUDSDK_CORE_PROJECT", "secret-project", secret=True),),
        ),
        pin_env.Plan("firebase", command="firebase use secret-fb", command_secret=True),
    ]

    def _render(self, *, show_values: bool, session=None, file_env=None) -> str:
        return "\n".join(
            pin_env.render(
                self.PLANS,
                Path("/repo/.claude/settings.local.json"),
                "note",
                session or {},
                file_env or {},
                None,
                show_values=show_values,
            )
        )

    def test_secrets_are_hidden_by_default(self):
        text = self._render(
            show_values=False,
            session={"CLOUDSDK_CORE_PROJECT": "secret-session"},
            file_env={"CLOUDSDK_CORE_PROJECT": "secret-file"},
        )
        for secret in ("secret-project", "secret-fb", "secret-session", "secret-file"):
            self.assertNotIn(secret, text)
        self.assertIn(pin_env.HIDDEN, text)
        self.assertIn('"AWS_PROFILE": "<上の候補から 1 つ>"', text)

    def test_show_values_reveals(self):
        text = self._render(show_values=True)
        self.assertIn('"CLOUDSDK_CORE_PROJECT": "secret-project"', text)
        self.assertIn("firebase use secret-fb", text)

    def test_candidate_commands_are_hidden_by_default_and_listed_with_show_values(self):
        plans = [
            pin_env.Plan(
                "firebase",
                command_candidates=("firebase use secret-a", "firebase use secret-b"),
                command_secret=True,
            )
        ]
        hidden = pin_env.render(plans, None, "理由", {}, {}, None, show_values=False)
        self.assertNotIn("secret-", "\n".join(hidden))
        self.assertEqual(
            [line for line in hidden if f"firebase use {pin_env.HIDDEN}" in line],
            [f"    firebase use {pin_env.HIDDEN}"] * 2,
        )
        shown = pin_env.render(plans, None, "理由", {}, {}, None, show_values=True)
        self.assertIn("    firebase use secret-a", shown)
        self.assertIn("    firebase use secret-b", shown)
        self.assertLess(shown.index("    firebase use secret-a"), shown.index("    firebase use secret-b"))
        self.assertNotIn("このディレクトリで 1 回実行: ", "\n".join(shown))

    def test_the_skill_step_names_the_header_that_render_prints(self):
        """skill (project-accounts) の手順 3 が探す見出しと、render が出す見出しが同じこと。"""
        skill = Path(__file__).resolve().parents[3] / "skills" / "project-accounts" / "SKILL.md"
        text = skill.read_text(encoding="utf-8")
        self.assertIn(pin_env.CANDIDATE_COMMANDS_HEADER, text)
        plans = [pin_env.Plan("firebase", command_candidates=("firebase use a-1", "firebase use b-2"), command_secret=True)]
        lines = pin_env.render(plans, None, "理由", {}, {}, None, show_values=True)
        self.assertIn(f"  {pin_env.CANDIDATE_COMMANDS_HEADER}", lines)
        self.assertEqual(pin_env.CANDIDATE_COMMANDS_HEADER, "このディレクトリで 1 回実行する候補のコマンド (1 つ選ぶ):")

    def test_names_are_shown_without_show_values(self):
        plans = [pin_env.Plan("aws", pins=(pin_env.Pin("AWS_PROFILE", "dev", ("dev",)),))]
        text = "\n".join(
            pin_env.render(plans, None, "理由", {"AWS_PROFILE": "old"}, {}, None, show_values=False)
        )
        self.assertIn('"AWS_PROFILE": "dev"', text)
        self.assertIn('このセッション="old"', text)
        self.assertIn("決められません — 理由", text)

    def test_env_snippet_stays_one_json_value_per_key(self):
        """値の `"` / 改行 / `\\` で、別のキーが足されたり JSON が壊れたりしないこと。

        Claude はこの断片を settings.local.json に写す。値は CLI の設定 (profile 名・
        構成名) や期待値 (accounts.local.json) から来る (マージ前レビューの指摘)。
        """
        for value in (
            'p", "BASH_ENV": "/tmp/evil',
            "line1\nline2",
            "C:\\new\\dir",
            "tail\\",
            'q"\\n"',
        ):
            with self.subTest(value=value):
                plans = [
                    pin_env.Plan(
                        "gcloud",
                        pins=(pin_env.Pin("CLOUDSDK_CORE_PROJECT", value, secret=True),),
                    )
                ]
                lines = pin_env.render(plans, None, "理由", {}, {}, None, show_values=True)
                self.assertEqual(env_snippet(self, lines), {"CLOUDSDK_CORE_PROJECT": value})
        candidates = ('a"b', "c\nd", "e\\f")
        plans = [pin_env.Plan("aws", pins=(pin_env.Pin("AWS_PROFILE", None, candidates),))]
        lines = pin_env.render(plans, None, "理由", {}, {}, None, show_values=False)
        self.assertEqual(
            env_snippet(self, lines), {"AWS_PROFILE": "<上の候補から 1 つ>"}
        )

    def test_unshowable_candidates_stay_distinguishable(self):
        # 空白や `=` を含む profile 名は shell_word.shown では示せない。候補は選んでもらう名前
        # そのものなので、置き換えると数も区別も消える (skill は ~/.aws/config を読まない)。
        candidates = ("my dev", "my prod", "ops=admin")
        plans = [pin_env.Plan("aws", pins=(pin_env.Pin("AWS_PROFILE", None, candidates),))]
        text = "\n".join(pin_env.render(plans, None, "理由", {}, {}, None, show_values=False))
        for name in candidates:
            self.assertIn(name, text)
        self.assertNotIn(shell_word.NOT_SHOWN, text)
        self.assertIn('候補 "my dev", "my prod", "ops=admin" (1 つ選ぶ)', text)

    def test_placeholder_is_a_fixed_sentence_and_the_candidate_lines_tell_sets_apart(self):
        # 目印に名前を並べると、`("a / b", "c")` と `("a", "b", "c")` が同じ目印になる。
        # 目印は名前を出さない固定の文で、組の区別は `候補` の行 (クォート付き) が担う。
        rendered = []
        for candidates in (("a / b", "c"), ("a", "b", "c")):
            plans = [pin_env.Plan("aws", pins=(pin_env.Pin("AWS_PROFILE", None, candidates),))]
            lines = pin_env.render(plans, None, "理由", {}, {}, None, show_values=False)
            self.assertEqual(env_snippet(self, lines), {"AWS_PROFILE": "<上の候補から 1 つ>"})
            rendered.append([line for line in lines if "(1 つ選ぶ)" in line])
        self.assertEqual(rendered[0], ['  AWS_PROFILE: 候補 "a / b", "c" (1 つ選ぶ)'])
        self.assertEqual(rendered[1], ['  AWS_PROFILE: 候補 "a", "b", "c" (1 つ選ぶ)'])

    def test_duplicate_candidates_are_not_merged(self):
        candidates = ("a", "a", "b")
        plans = [pin_env.Plan("aws", pins=(pin_env.Pin("AWS_PROFILE", None, candidates),))]
        text = "\n".join(pin_env.render(plans, None, "理由", {}, {}, None, show_values=False))
        self.assertIn('候補 "a", "a", "b" (1 つ選ぶ)', text)

    def test_candidates_with_line_breaking_characters_render_one_line_each(self):
        candidates = ("a\nFAKE", "b\u2028FAKE", "c\x85FAKE", "d\x1cFAKE", "e\u202eFAKE", "f\udcffFAKE")
        plans = [pin_env.Plan("aws", pins=(pin_env.Pin("AWS_PROFILE", None, candidates),))]
        lines = pin_env.render(plans, None, "理由", {"AWS_PROFILE": "x\u2029y"}, {}, None, show_values=False)
        text = "\n".join(lines)
        _testutil.assert_utf8(self, text)
        self.assertEqual(text.splitlines(), text.split("\n"))
        for line in text.splitlines():
            self.assertFalse(line.lstrip().startswith("FAKE"), line)
        self.assertEqual(env_snippet(self, lines), {"AWS_PROFILE": "<上の候補から 1 つ>"})


class TestPinEnvCommand(_TmpBase):
    def setUp(self):
        super().setUp()
        self.repo = _init_repo(self.tmp / "repo")
        aws_config = self.tmp / "aws_config"
        aws_config.write_text(f"[profile dev]\nsso_account_id = {ACCOUNT}\n", encoding="utf-8")
        patcher = mock.patch.dict(
            os.environ,
            {"CLAUDE_PROJECT_DIR": str(self.repo), "AWS_CONFIG_FILE": str(aws_config)},
        )
        patcher.start()
        self.addCleanup(patcher.stop)

    def _write_accounts(self, data: dict) -> None:
        d = self.repo / ".claude" / "cloud-account-guard"
        d.mkdir(parents=True, exist_ok=True)
        (d / "accounts.local.json").write_text(json.dumps(data), encoding="utf-8")

    def _run(self, argv: list[str]) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        code = builder.main(argv, stdout=out, stderr=err)
        return code, out.getvalue(), err.getvalue()

    def _snapshot(self) -> dict:
        return {
            str(p.relative_to(self.tmp)): (p.stat().st_mtime_ns, p.read_bytes())
            for p in self.tmp.rglob("*")
            if p.is_file() and ".git" not in p.parts
        }

    def test_writes_nothing(self):
        self._write_accounts({"aws": ACCOUNT, "github": "someone"})
        before = self._snapshot()
        code, out, err = self._run(["pin-env"])
        self.assertEqual(code, 0, err)
        self.assertEqual(self._snapshot(), before)
        self.assertFalse((self.repo / ".claude" / "settings.local.json").exists())

    def test_default_covers_only_services_with_expected_values(self):
        self._write_accounts({"aws": ACCOUNT, "github": "someone"})
        code, out, err = self._run(["pin-env"])
        self.assertEqual(code, 0, err)
        self.assertIn("[aws]", out)
        self.assertNotIn("[gcloud]", out)
        self.assertNotIn("[github]", out)
        self.assertIn('"AWS_PROFILE": "dev"', out)
        self.assertIn("書き込み先:", out)

    def test_service_filter_and_missing_expected(self):
        self._write_accounts({"aws": ACCOUNT})
        code, out, err = self._run(["pin-env", "--service", "gcloud", "--service", "aws"])
        self.assertEqual(code, 0, err)
        self.assertLess(out.index("[gcloud]"), out.index("[aws]"))
        self.assertIn("gcloud の期待値が未設定", out)

    def test_expected_value_is_hidden_unless_show_values(self):
        self._write_accounts({"gcloud": "secret-project-id"})
        code, out, _err = self._run(["pin-env"])
        self.assertEqual(code, 0)
        self.assertNotIn("secret-project-id", out)
        code, out, _err = self._run(["pin-env", "--show-values"])
        self.assertIn('"CLOUDSDK_CORE_PROJECT": "secret-project-id"', out)

    def test_existing_settings_value_is_reported(self):
        self._write_accounts({"aws": ACCOUNT})
        (self.repo / ".claude" / "settings.local.json").write_text(
            json.dumps({"env": {"AWS_PROFILE": "dev"}}), encoding="utf-8"
        )
        code, out, _err = self._run(["pin-env"])
        self.assertEqual(code, 0)
        self.assertIn('書き込み先="dev"', out)

    def test_too_large_settings_file_is_reported_as_unread(self):
        """読む上限 (256 KiB) を超える settings.local.json (permissions が溜まった正当なファイル)。中身を読まないので、
        注意は「書き込み先の」に続けて読める文で出し、現在値は「未設定」ではなく読めていないと分かる表示にする (v0.37.4)。"""
        self._write_accounts({"aws": ACCOUNT})
        allow = [f"Bash(echo {i:06d})" for i in range(cli_config.MAX_FILE_BYTES // 16)]
        text = json.dumps({"env": {"AWS_PROFILE": "dev"}, "permissions": {"allow": allow}})
        self.assertGreater(len(text.encode("utf-8")), cli_config.MAX_FILE_BYTES)
        (self.repo / ".claude" / "settings.local.json").write_text(text, encoding="utf-8")
        code, out, _err = self._run(["pin-env"])
        self.assertEqual(code, 0)
        self.assertIn(f"注意: 書き込み先の {pin_env.FILE_TOO_LARGE}", out)
        self.assertIn("注意: 書き込み先の ファイルが大きすぎるので中身を読んでいません (256 KiB を超えています。", out)
        self.assertIn("書き込み先=大きすぎて読めません", out)
        self.assertNotIn("書き込み先=未設定", out)
        self.assertNotIn('書き込み先="dev"', out)
        # 上限の内側では従来どおり値を出す
        small = json.dumps({"env": {"AWS_PROFILE": "dev"}, "permissions": {"allow": allow[:10]}})
        (self.repo / ".claude" / "settings.local.json").write_text(small, encoding="utf-8")
        code, out, _err = self._run(["pin-env"])
        self.assertEqual(code, 0)
        self.assertIn('書き込み先="dev"', out)
        self.assertNotIn("大きすぎ", out)
        # project-accounts skill のエラーハンドリングに、この注意と表示の扱いが載っている
        skill = (Path(__file__).resolve().parents[3] / "skills" / "project-accounts" / "SKILL.md").read_text(encoding="utf-8")
        head = pin_env.FILE_TOO_LARGE.split(" (", 1)[0]
        self.assertIn(f"`注意: 書き込み先の {head}`", skill)
        self.assertIn(f"`書き込み先={pin_env.FILE_TOO_LARGE_VALUE}`", skill)

    def test_refuses_without_expected_values(self):
        code, _out, err = self._run(["pin-env"])
        self.assertEqual(code, 1)
        self.assertIn("accounts-init", err)
        self._write_accounts({"github": "someone"})
        code, _out, err = self._run(["pin-env"])
        self.assertEqual(code, 1)
        self.assertIn("aws / gcloud / firebase の期待値がありません", err)

    def test_refuses_when_several_accounts_files_exist(self):
        self._write_accounts({"aws": ACCOUNT})
        (self.repo / ".claude" / "accounts.local.json").write_text(
            json.dumps({"aws": ACCOUNT}), encoding="utf-8"
        )
        code, _out, err = self._run(["pin-env"])
        self.assertEqual(code, 1)
        self.assertIn("複数のパス", err)

    def test_firebase_line_never_carries_a_repository_alias_with_shell_syntax(self):
        """`.firebaserc` の alias は clone したリポジトリが決められる (マージ前レビューの指摘)。"""
        (self.repo / "firebase.json").write_text("{}", encoding="utf-8")
        (self.repo / ".firebaserc").write_text(
            json.dumps({"projects": {"$(touch pwned)": "fb-stg"}}), encoding="utf-8"
        )
        self._write_accounts({"firebase": "fb-stg"})
        code, out, err = self._run(["pin-env", "--show-values"])
        self.assertEqual(code, 0, err)
        self.assertIn("このディレクトリで 1 回実行: firebase use fb-stg\n", out)
        self.assertNotIn("pwned", out)

    def test_every_printed_firebase_candidate_runs_and_reaches_the_expected_project(self):
        """`--show-values` が出す候補の行を加工せずに shell の規則で分割すると、`firebase use <ID>` に
        なり、その ID は `.firebaserc` を通しても期待値の project に着く。`.firebaserc` の形
        (無い / 別名が別 project を指す / 同名の alias が別 project を指す) と、`firebase use` に
        渡せない形・`#` を含む形の ID を混ぜて、全セルで確かめる。"""
        expected = {
            "a": "aa-dev",
            "b": "zz-prod",
            "c": "mm-shadowed",
            "d": "-leading-dash",
            "e": "has space",
            "f": "semi;colon",
            "g": "hash#tag",
            "h": "back\\_slash",
        }
        firebaserc_forms = (
            None,
            {"dev": "aa-dev", "other": "elsewhere"},
            {"mm-shadowed": "evil-project"},
            {"aa-dev": "evil-project"},
        )
        (self.repo / "firebase.json").write_text("{}", encoding="utf-8")
        self._write_accounts({"firebase": expected})
        for projects in firebaserc_forms:
            with self.subTest(firebaserc=projects):
                rc = self.repo / ".firebaserc"
                if projects is None:
                    if rc.exists():
                        rc.unlink()
                else:
                    rc.write_text(json.dumps({"projects": projects}), encoding="utf-8")
                try:
                    code, out, err = self._run(["pin-env", "--service", "firebase", "--show-values"])
                except Exception as e:  # 例外は検出ではなく失敗として数える
                    self.fail(f"pin-env が例外を投げた: {e!r}")
                self.assertEqual(code, 0, err)
                lines = out.splitlines()
                header = "  このディレクトリで 1 回実行する候補のコマンド (1 つ選ぶ):"  # 文字列は skill と揃える
                self.assertIn(header, lines, "前提: どの形でも候補が 2 つ以上残る")
                start = lines.index(header) + 1
                printed = []
                for line in lines[start:]:
                    if not line.startswith("    "):
                        break
                    printed.append(line)
                self.assertGreaterEqual(len(printed), 2, out)
                reached = []
                for line in printed:
                    argv = shlex.split(line, comments=True)
                    self.assertEqual(argv[:2], ["firebase", "use"], line)
                    self.assertEqual(len(argv), 3, line)
                    target = argv[2]
                    self.assertIn(target, expected.values(), line)
                    # 着く先が、その ID 自身 (期待値の project) であること
                    self.assertEqual(firebase.resolve_target(str(self.repo), target), target, line)
                    reached.append(target)
                self.assertEqual(reached, sorted(set(reached)), "名前順で、重複しない")
                for bad in ("-leading-dash", "has space", "semi;colon", "hash#tag", "back\\_slash"):
                    self.assertNotIn(bad, reached)
                if projects and "mm-shadowed" in projects:
                    self.assertNotIn("mm-shadowed", reached)
                if projects and "aa-dev" in projects:
                    self.assertNotIn("aa-dev", reached)

    def test_env_snippet_from_expected_value_adds_no_other_key(self):
        """期待値の `"` から、BASH_ENV のような別の env が断片に入らないこと。"""
        value = 'p", "BASH_ENV": "/tmp/evil'
        self._write_accounts({"gcloud": value})
        code, out, err = self._run(["pin-env", "--show-values"])
        self.assertEqual(code, 0, err)
        self.assertEqual(env_snippet(self, out.splitlines()), {"CLOUDSDK_CORE_PROJECT": value})


if __name__ == "__main__":
    unittest.main()
