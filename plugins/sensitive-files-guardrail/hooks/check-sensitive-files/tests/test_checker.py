"""checker.find_sensitive_files / load_patterns の挙動テスト。

ローカル git repo を tmpdir に作り、tracked/untracked と .gitignore の組合せで
期待通り block 対象が列挙されることを確認する。
"""
from __future__ import annotations

import io
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from _testutil import HermeticGitTestCase
from _testutil import git as _git
from _testutil import init_repo as _init_repo

from checker import (  # noqa: E402
    _ls_tracked,
    _parse_patterns_text,
    find_sensitive_files,
    in_submodule,
    is_git_repo,
    load_patterns,
    repo_context,
    submodule_paths,
)


class BaseWithTmpDir(HermeticGitTestCase):
    """tmpdir と HOME / XDG の隔離だけを用意し、repo は作らない。

    git を mock するテストと git を呼ばないテスト用 (repo を作る ``init_repo`` は git を起動する
    固定費がかかる)。``self.repo`` は空のディレクトリで、git の repo ではない。
    """

    def setUp(self):
        super().setUp()
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(self._cleanup)
        # HOME と XDG を tmpdir に隔離 (ローカル patterns を汚染しない)
        self.home_dir = Path(self.tmp) / "home"
        self.xdg_dir = Path(self.tmp) / "xdg"
        self.home_dir.mkdir()
        self.xdg_dir.mkdir()
        self._env_patcher = mock.patch.dict(
            os.environ,
            {
                "HOME": str(self.home_dir), "USERPROFILE": str(self.home_dir),
                "XDG_CONFIG_HOME": str(self.xdg_dir),
            },
        )
        self._env_patcher.start()
        self.addCleanup(self._env_patcher.stop)

        self.repo = Path(self.tmp) / "repo"
        self.repo.mkdir()
        # plugin 内 patterns.txt を流用
        self.patterns_file = (
            Path(__file__).resolve().parent.parent / "patterns.txt"
        )

    def _cleanup(self):
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _stop_git_discovery_above_tmp(self):
        """git の repo 探索を tmp の親で止める (「repo の外」を作る)。

        TMPDIR が git repo の中だと、tmp の上の repo が見つかってしまう。天井は探索の対象
        (cwd) の親でなければ効かないので、tmp 自身ではなくその親を指す。
        """
        patcher = mock.patch.dict(
            os.environ, {"GIT_CEILING_DIRECTORIES": str(Path(self.tmp).resolve().parent)}
        )
        patcher.start()
        self.addCleanup(patcher.stop)


class BaseWithTmpRepo(BaseWithTmpDir):
    def setUp(self):
        super().setUp()
        _init_repo(str(self.repo))

    def _write(self, rel: str, content: str = "x\n") -> Path:
        p = self.repo / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content)
        return p

    def _track(self, rel: str) -> None:
        _git(["add", rel], str(self.repo))
        _git(["commit", "-m", "add", rel], str(self.repo))


class TestIsGitRepo(BaseWithTmpRepo):
    def test_true_inside_repo(self):
        self.assertTrue(is_git_repo(str(self.repo)))

    def test_false_outside_repo(self):
        self._stop_git_discovery_above_tmp()
        self.assertFalse(is_git_repo(self.tmp))


class TestRepoContext(BaseWithTmpRepo):
    """``repo_context`` (0.19.0): toplevel と cwd prefix を 1 回の rev-parse で得る。"""

    def test_root_has_empty_prefix(self):
        ctx = repo_context(str(self.repo))
        self.assertIsNotNone(ctx)
        toplevel, prefix = ctx
        self.assertEqual(Path(toplevel).resolve(), self.repo.resolve())
        self.assertEqual(prefix, "")

    def test_subdirectory_prefix_has_trailing_slash(self):
        sub = self.repo / "sub" / "deep"
        sub.mkdir(parents=True)
        ctx = repo_context(str(sub))
        self.assertIsNotNone(ctx)
        toplevel, prefix = ctx
        self.assertEqual(Path(toplevel).resolve(), self.repo.resolve())
        self.assertEqual(prefix, "sub/deep/")

    def test_non_git_dir_is_none(self):
        self._stop_git_discovery_above_tmp()
        self.assertIsNone(repo_context(self.tmp))


class TestGitFailureVisibility(BaseWithTmpDir):
    """内部バックログ: git 呼出自体の失敗 (git 未インストール / 応答なし) を
    「機密ファイルなし」(cwd が git 管理外、または単に該当ファイルが無い) と
    区別して stderr に報告する。fail-open の挙動 (呼出元は空リストのまま扱う)
    自体は変えない。

    ここの 2 件は git の起動を mock するので repo を作らない。実際の git で
    黙ることを見る 2 件は ``TestGitFailureVisibilityStaysSilent``。
    """

    def test_file_not_found_reports_git_unavailable(self):
        with mock.patch(
            "checker.subprocess.run", side_effect=FileNotFoundError("no git")
        ), mock.patch("sys.stderr", new_callable=io.StringIO) as fake_err:
            result = is_git_repo(self.tmp)
        self.assertFalse(result)
        self.assertIn(
            "git_unavailable: FileNotFoundError", fake_err.getvalue()
        )

    def test_timeout_reports_git_unavailable(self):
        with mock.patch(
            "checker.subprocess.run",
            side_effect=subprocess.TimeoutExpired(cmd="git", timeout=10),
        ), mock.patch("sys.stderr", new_callable=io.StringIO) as fake_err:
            result = repo_context(str(self.repo))
        self.assertIsNone(result)
        self.assertIn("git_unavailable: TimeoutExpired", fake_err.getvalue())


class TestGitFailureVisibilityStaysSilent(BaseWithTmpRepo):
    """``TestGitFailureVisibility`` の続き: 実際の git が成功する / cwd が git
    管理外のときは ``git_unavailable`` を出さない。"""

    def test_non_repo_cwd_stays_silent(self):
        # 「cwd が git 管理外」は git 呼出の失敗ではなく正常系。誤って
        # git_unavailable を出してはいけない (可視性を足すだけで判定に
        # 影響しないことの回帰確認)。
        self._stop_git_discovery_above_tmp()
        with mock.patch("sys.stderr", new_callable=io.StringIO) as fake_err:
            result = repo_context(self.tmp)
        self.assertIsNone(result)
        self.assertNotIn("git_unavailable", fake_err.getvalue())

    def test_successful_call_stays_silent(self):
        with mock.patch("sys.stderr", new_callable=io.StringIO) as fake_err:
            result = repo_context(str(self.repo))
        self.assertIsNotNone(result)
        self.assertNotIn("git_unavailable", fake_err.getvalue())


class TestSharedGitBudget(BaseWithTmpDir):
    """0.32.0 (内部バックログ): hook 全体で共有する時間予算。

    従来は呼出単位の上限 (1 回 10s) しか無く、``rev-parse`` / ``ls-files`` 系 /
    submodule のネスト段数ぶんを直列に呼ぶため合計が hook timeout (15s) を
    容易に超えた。到達すると Claude Code は出力を discard するので、報告が
    1 byte も出ない**無音の fail-open** になる。

    どのテストも git の起動を mock するか git を呼ばないので repo を作らない。
    """

    def test_per_call_timeout_is_capped_by_remaining_budget(self):
        from budget import Deadline
        deadline = Deadline(total=3.0, per_call_cap=10.0)
        with mock.patch("checker.subprocess.run") as run:
            run.return_value = subprocess.CompletedProcess(
                args=["git"], returncode=0, stdout="true\n", stderr=""
            )
            is_git_repo(self.tmp, deadline)
        # 残予算 (≈3s) が per-call cap (10s) より小さいので残予算側が使われる
        self.assertLessEqual(run.call_args.kwargs["timeout"], 3.0)
        self.assertGreater(run.call_args.kwargs["timeout"], 0)

    def test_without_deadline_keeps_the_legacy_fixed_timeout(self):
        """``deadline`` を渡さない呼出は従来どおり固定 10s (後方互換)。"""
        with mock.patch("checker.subprocess.run") as run:
            run.return_value = subprocess.CompletedProcess(
                args=["git"], returncode=0, stdout="true\n", stderr=""
            )
            is_git_repo(self.tmp)
        self.assertEqual(run.call_args.kwargs["timeout"], 10)

    def test_exhausted_budget_skips_the_call_and_reports(self):
        """予算切れなら git を**呼ばず**、黙らず stderr に 1 行出す。"""
        from budget import Deadline
        deadline = Deadline(total=0.0)
        with mock.patch("checker.subprocess.run") as run, mock.patch(
            "sys.stderr", new_callable=io.StringIO
        ) as fake_err:
            result = is_git_repo(self.tmp, deadline)
        run.assert_not_called()
        self.assertFalse(result)
        self.assertIn("git_budget_exceeded", fake_err.getvalue())
        self.assertTrue(deadline.exceeded)

    def test_call_timeout_marks_the_budget_as_exceeded(self):
        """呼出が timeout したことも「打ち切った」として呼出側に伝える。"""
        from budget import Deadline
        deadline = Deadline(total=12.0)
        with mock.patch(
            "checker.subprocess.run",
            side_effect=subprocess.TimeoutExpired(cmd="git", timeout=10),
        ), mock.patch("sys.stderr", new_callable=io.StringIO):
            is_git_repo(self.tmp, deadline)
        self.assertTrue(deadline.exceeded)

    def test_matching_loop_is_also_bounded(self):
        """git 呼出だけでなく ``is_sensitive`` のループも締切を見る。

        git だけ縛っても ``is_sensitive`` × ファイル数 × rule 数 のコストは
        縛れず、hook timeout に到達すれば報告が丸ごと消える。
        """
        import checker
        from budget import Deadline
        names = [f"f{i:05d}.txt" for i in range(1500)] + [".env"]
        rules = [("*.env", False), (".env", False)]
        deadline = Deadline(total=12.0)
        with mock.patch.object(checker, "_ls_tracked", return_value=names), \
                mock.patch.object(checker, "_run_git_nul", return_value=[]), \
                mock.patch.object(deadline, "expired", return_value=True):
            found = checker.find_sensitive_files(
                self.tmp, rules, deadline=deadline
            )
        # 締切に当たった時点で打ち切る (末尾の .env には到達しない)
        self.assertEqual(found, [])
        self.assertTrue(deadline.exceeded)

    def test_matching_loop_completes_within_budget(self):
        """予算内なら従来どおり全件走査する (打ち切りが誤発火しない)。"""
        import checker
        from budget import Deadline
        names = [f"f{i:05d}.txt" for i in range(1500)] + [".env"]
        rules = [(".env", False)]
        deadline = Deadline(total=60.0)
        with mock.patch.object(checker, "_ls_tracked", return_value=names), \
                mock.patch.object(checker, "_run_git_nul", return_value=[]):
            found = checker.find_sensitive_files(
                self.tmp, rules, deadline=deadline
            )
        self.assertEqual(found, [{"path": ".env", "status": "tracked"}])
        self.assertFalse(deadline.exceeded)

    def test_budget_stays_below_the_configured_hook_timeout(self):
        """予算が `hooks.json` の Stop timeout より小さいことを固定する。

        この 2 つは別ファイルにあり、**hook timeout を下げると予算が黙って
        無意味になる** (予算に到達する前に Claude Code が hook を kill し、
        このチケットが直した無音の fail-open に戻る)。どちらを動かしても
        気付けるようテストで突合する。
        """
        import json

        from budget import DEFAULT_BUDGET_SECONDS

        hooks_json = (
            Path(__file__).resolve().parent.parent.parent / "hooks.json"
        )
        config = json.loads(hooks_json.read_text())
        timeouts = [
            h["timeout"]
            for entry in config["hooks"]["Stop"]
            for h in entry["hooks"]
            if "timeout" in h
        ]
        self.assertTrue(timeouts, "Stop hook の timeout が hooks.json に無い")
        # 超過を検出した後に reason を組んで stdout に書き切る時間が要るため、
        # 「小さい」だけでなく最低 1 秒の余裕を要求する。
        self.assertLessEqual(
            DEFAULT_BUDGET_SECONDS + 1.0,
            min(timeouts),
            "予算が Stop timeout に対して余裕不足 (budget.py と hooks.json の"
            " どちらかを直す)",
        )

    def test_deadline_slice_and_expired_contract(self):
        from budget import MIN_USEFUL_SECONDS, Deadline
        d = Deadline(total=5.0, per_call_cap=2.0)
        self.assertFalse(d.expired())
        self.assertEqual(d.slice(), 2.0)  # cap 側が小さい
        self.assertFalse(d.exceeded)  # 照会だけでは立たない
        spent = Deadline(total=MIN_USEFUL_SECONDS / 2)
        self.assertTrue(spent.expired())
        self.assertFalse(spent.exceeded, "expired() は exceeded を立てない")
        self.assertIsNone(spent.slice())
        self.assertTrue(spent.exceeded)


class TestLsTrackedFallback(BaseWithTmpRepo):
    """``_ls_tracked`` の ``--recurse-submodules`` 非対応 (古い git) fallback。

    ``--recurse-submodules`` が認識されない古い git では、そのフラグ付きの
    呼出は空リストを返す。``_ls_tracked`` はこのとき素の ``ls-files`` に
    フォールバックする (内部バックログ、従来は直接テスト無し)。
    """

    def test_falls_back_to_plain_ls_files_when_recurse_flag_returns_empty(self):
        self._write(".env", "KEY=1\n")
        self._track(".env")
        with mock.patch(
            "checker._run_git_nul", side_effect=[[], [".env"]]
        ) as mocked:
            result = _ls_tracked(str(self.repo))
        self.assertEqual(result, [".env"])
        self.assertEqual(mocked.call_count, 2)
        first_args = mocked.call_args_list[0].args[0]
        second_args = mocked.call_args_list[1].args[0]
        self.assertIn("--recurse-submodules", first_args)
        self.assertNotIn("--recurse-submodules", second_args)

    def test_does_not_fall_back_when_recurse_flag_succeeds(self):
        # フラグ付きの 1 回目で結果が返れば、2 回目 (fallback) は呼ばれない。
        with mock.patch(
            "checker._run_git_nul", side_effect=[[".env"]]
        ) as mocked:
            result = _ls_tracked(str(self.repo))
        self.assertEqual(result, [".env"])
        self.assertEqual(mocked.call_count, 1)


class TestFindSensitiveFiles(BaseWithTmpRepo):
    def test_tracked_env_blocked_even_if_gitignored(self):
        """#5 回帰: .env が tracked + .gitignore 済みでも block される。"""
        self._write(".env", "DATABASE_URL=x\n")
        self._track(".env")
        # 後から .gitignore に追加
        self._write(".gitignore", ".env\n")
        self._track(".gitignore")
        rules = load_patterns(self.patterns_file)
        result = find_sensitive_files(str(self.repo), rules)
        paths = {(r["path"], r["status"]) for r in result}
        self.assertIn((".env", "tracked"), paths)

    def test_tracked_env_production(self):
        self._write(".env.production", "SECRET=y\n")
        self._track(".env.production")
        rules = load_patterns(self.patterns_file)
        result = find_sensitive_files(str(self.repo), rules)
        paths = {r["path"] for r in result}
        self.assertIn(".env.production", paths)

    def test_untracked_env_production_blocked(self):
        self._write(".env.production", "SECRET=y\n")
        rules = load_patterns(self.patterns_file)
        result = find_sensitive_files(str(self.repo), rules)
        paths = {(r["path"], r["status"]) for r in result}
        self.assertIn((".env.production", "untracked"), paths)

    def test_excluded_names_are_not_reported(self):
        """除外 rule に当たる名前は報告しない。ラベルは統合前のテスト名。"""
        cases = (
            ("test_example_file_excluded", ".env.example", "FOO=bar\n"),
            ("test_public_key_excluded", "id_rsa.pub", "ssh-rsa AAA...\n"),
            ("test_credentials_example_excluded", "credentials.example.json", "{}\n"),
        )
        rules = load_patterns(self.patterns_file)
        for label, name, content in cases:
            with self.subTest(label):
                self._write(name, content)
                result = find_sensitive_files(str(self.repo), rules)
                paths = {r["path"] for r in result}
                self.assertNotIn(name, paths)

    def test_private_key_detected(self):
        self._write("id_rsa", "-----BEGIN...\n")
        self._write("foo.pem", "-----BEGIN...\n")
        rules = load_patterns(self.patterns_file)
        result = find_sensitive_files(str(self.repo), rules)
        paths = {r["path"] for r in result}
        self.assertIn("id_rsa", paths)
        self.assertIn("foo.pem", paths)

    def test_non_ascii_tracked_name_detected_under_default_quotepath(self):
        """0.30.0: git 既定 ``core.quotePath=true`` でも非 ASCII 名を検出する。

        改行区切りの ``git ls-files`` は ``日本語/.env`` / ``鍵.pem`` を
        ``"\\346\\227\\245..."`` の 8 進エスケープ + 引用符で返し、pattern に
        一致しなかった (tracked な機密ファイルの guard bypass)。``-z`` で素の
        名前を受ける。quotePath は明示的に既定 (true) を固定して git のユーザー
        設定に依存しないようにする。
        """
        _git(["config", "core.quotePath", "true"], str(self.repo))
        self._write("日本語/.env", "SECRET=y\n")
        self._track("日本語/.env")
        self._write("鍵.pem", "-----BEGIN...\n")
        self._track("鍵.pem")
        rules = load_patterns(self.patterns_file)
        result = find_sensitive_files(str(self.repo), rules)
        paths = {(r["path"], r["status"]) for r in result}
        self.assertIn(("日本語/.env", "tracked"), paths)
        self.assertIn(("鍵.pem", "tracked"), paths)

    def test_non_ascii_untracked_name_detected_under_default_quotepath(self):
        _git(["config", "core.quotePath", "true"], str(self.repo))
        self._write("日本語/.env", "SECRET=y\n")
        self._write("鍵.pem", "-----BEGIN...\n")
        rules = load_patterns(self.patterns_file)
        result = find_sensitive_files(str(self.repo), rules)
        paths = {(r["path"], r["status"]) for r in result}
        self.assertIn(("日本語/.env", "untracked"), paths)
        self.assertIn(("鍵.pem", "untracked"), paths)

    def test_space_and_quote_in_name_detected(self):
        """二重引用符を含む名前は quotePath の引用対象 (判別的)。空白のみの名前は
        引用されない (実測) ので、そちらは回帰用 (旧コードでも通る)。"""
        if os.name == "nt":
            self.skipTest('Windows のファイル名には `"` を含められない')
        _git(["config", "core.quotePath", "true"], str(self.repo))
        self._write('my "secret".pem', "-----BEGIN...\n")
        self._track('my "secret".pem')
        self._write("sub dir/.env.production", "SECRET=y\n")
        rules = load_patterns(self.patterns_file)
        result = find_sensitive_files(str(self.repo), rules)
        paths = {(r["path"], r["status"]) for r in result}
        self.assertIn(('my "secret".pem', "tracked"), paths)
        self.assertIn(("sub dir/.env.production", "untracked"), paths)

    def test_newline_in_name_detected_regardless_of_quotepath(self):
        """改行入り名は ``core.quotePath=false`` でも引用される (git 仕様) ため、
        ユーザーの git 設定に依らず改行区切り実装との差を判別できる fixture。"""
        if os.name == "nt":
            self.skipTest("Windows のファイル名には改行を含められない")
        _git(["config", "core.quotePath", "false"], str(self.repo))
        name = "new\nline.pem"
        self._write(name, "-----BEGIN...\n")
        self._track(name)
        rules = load_patterns(self.patterns_file)
        result = find_sensitive_files(str(self.repo), rules)
        paths = {(r["path"], r["status"]) for r in result}
        self.assertIn((name, "tracked"), paths)

    def test_gitignored_untracked_not_reported(self):
        """untracked なら .gitignore 済みは報告されない (ls-files --exclude-standard の働き)。"""
        self._write(".gitignore", ".env.production\n")
        self._track(".gitignore")
        self._write(".env.production", "SECRET=y\n")
        rules = load_patterns(self.patterns_file)
        result = find_sensitive_files(str(self.repo), rules)
        paths = {r["path"] for r in result}
        self.assertNotIn(".env.production", paths)

    def test_parts_match_parent_dir(self):
        """Step 3: Stop 側も parts 評価するようになった。

        親ディレクトリ名が機密 pattern に一致する場合、配下の任意ファイルも検出する。
        (``is_sensitive`` は basename → parts の順に last-match-wins)
        """
        self._write(".env/leak.txt", "secret\n")
        rules = load_patterns(self.patterns_file)
        result = find_sensitive_files(str(self.repo), rules)
        paths = {r["path"] for r in result}
        self.assertIn(".env/leak.txt", paths)

    def test_case_insensitive_by_default(self):
        """Step 3: 既定で case-insensitive。大文字の機密ファイル名も検出。"""
        self._write(".ENV", "KEY=v\n")
        self._write("ID_RSA", "-----BEGIN...\n")
        rules = load_patterns(self.patterns_file)
        result = find_sensitive_files(str(self.repo), rules)
        paths = {r["path"] for r in result}
        self.assertIn(".ENV", paths)
        self.assertIn("ID_RSA", paths)


class TestSuffixDotenvPattern(BaseWithTmpRepo):
    """0.34.0: 既定 patterns への ``*.env`` 追加 (Stop 側)。"""

    def test_suffix_dotenv_is_reported(self):
        for name in ("production.env", "local.env"):
            with self.subTest(name=name):
                self._write(name, "SECRET=y\n")
                rules = load_patterns(self.patterns_file)
                result = find_sensitive_files(str(self.repo), rules)
                self.assertIn(name, {r["path"] for r in result})

    def test_suffix_dotenv_template_is_excluded(self):
        self._write("foo.env.example", "FOO=bar\n")
        rules = load_patterns(self.patterns_file)
        result = find_sensitive_files(str(self.repo), rules)
        self.assertNotIn("foo.env.example", {r["path"] for r in result})


class TestNpmrcContentGate(BaseWithTmpRepo):
    """0.34.0: ``.npmrc`` は中身に認証らしい行があるときだけ報告する。

    判定の定義は ``hooks/_shared/npmrc.py``、判定表は ``docs/MATRIX.md`` の
    Stop handler 表。トークン値は実鍵形状の literal を避けて連結で組み立てる。
    """

    TOKEN = "npm_" + "x" * 36

    def _paths(self) -> set[str]:
        rules = load_patterns(self.patterns_file)
        return {r["path"] for r in find_sensitive_files(str(self.repo), rules)}

    def test_config_only_npmrc_is_not_reported(self):
        self._write(".npmrc", "engine-strict=true\nauto-install-peers=true\n")
        self.assertNotIn(".npmrc", self._paths())

    def test_config_only_npmrc_is_not_reported_when_tracked(self):
        self._write(".npmrc", "engine-strict=true\n")
        self._track(".npmrc")
        self.assertNotIn(".npmrc", self._paths())

    def test_npmrc_with_auth_line_is_reported(self):
        self._write(".npmrc", "//registry.example.invalid/:_authToken=" + self.TOKEN + "\n")
        self.assertIn(".npmrc", self._paths())

    def test_tracked_npmrc_with_auth_line_is_reported(self):
        self._write(".npmrc", "_auth=" + self.TOKEN + "\n")
        self._track(".npmrc")
        self.assertIn(".npmrc", self._paths())

    def test_undecodable_npmrc_is_reported(self):
        p = self.repo / ".npmrc"
        p.write_bytes("engine-strict=true\n".encode("utf-16"))
        self.assertIn(".npmrc", self._paths())

    def test_npmrc_in_subdirectory_is_resolved_against_cwd(self):
        # ``git ls-files`` は cwd 相対の path を返す。内容を読むときにその
        # 相対 path を cwd に結合していないと、サブディレクトリの ``.npmrc``
        # が「読めない」= 報告側に倒れて内容ゲートが効かなくなる。
        self._write("packages/app/.npmrc", "engine-strict=true\n")
        self.assertNotIn("packages/app/.npmrc", self._paths())

    def test_other_credential_files_are_unaffected(self):
        self._write(".pypirc", "just = config\n")
        self.assertIn(".pypirc", self._paths())


class TestLocalPatternsLoader(BaseWithTmpRepo):
    def _local_dir(self) -> Path:
        """0.6.0 の preferred パス (`~/.claude/sensitive-files-guardrail/`)。"""
        d = self.home_dir / ".claude" / "sensitive-files-guardrail"
        d.mkdir(parents=True, exist_ok=True)
        return d

    def test_local_pattern_adds_new_rule(self):
        # ローカルに `*.foo` を足すと foo.foo が検出される
        (self._local_dir() / "patterns.local.txt").write_text("*.foo\n")

        self._write("foo.foo", "x\n")
        rules = load_patterns(self.patterns_file)
        result = find_sensitive_files(str(self.repo), rules)
        paths = {r["path"] for r in result}
        self.assertIn("foo.foo", paths)

    def test_local_overrides_default_exclude(self):
        # 既定 !*.pub をローカル `*.pub` で打ち消す
        (self._local_dir() / "patterns.local.txt").write_text("*.pub\n")

        self._write("id_rsa.pub", "ssh-rsa...\n")
        rules = load_patterns(self.patterns_file)
        result = find_sensitive_files(str(self.repo), rules)
        paths = {r["path"] for r in result}
        self.assertIn("id_rsa.pub", paths)

    def test_local_missing_returns_defaults_only(self):
        rules_with_default = load_patterns(self.patterns_file)
        # ローカルを置いたケースと比較
        (self._local_dir() / "patterns.local.txt").write_text("*.extra\n")
        rules_with_local = load_patterns(self.patterns_file)
        self.assertEqual(
            rules_with_local, rules_with_default + [("*.extra", False)]
        )


class TestSubmoduleScan(BaseWithTmpRepo):
    """Step 6: submodule 内 tracked ファイルも検出対象 (``--recurse-submodules``)。

    submodule 内 **untracked** は ``git ls-files --others`` の仕様上範囲外で、
    README の既知制限として明記されている。
    """

    def setUp(self):
        super().setUp()
        # subrepo を独立 repo として初期化
        self.subrepo = Path(self.tmp) / "subrepo"
        self.subrepo.mkdir()
        _init_repo(str(self.subrepo))
        (self.subrepo / ".env").write_text("SUB_SECRET=v\n")
        (self.subrepo / "README.md").write_text("# sub\n")
        _git(["add", ".env"], str(self.subrepo))
        _git(["commit", "-m", "add env"], str(self.subrepo))
        _git(["add", "README.md"], str(self.subrepo))
        _git(["commit", "-m", "add readme"], str(self.subrepo))

    def _try_add_submodule(self) -> bool:
        """親 repo に subrepo を submodule として登録。環境非対応なら False。"""
        try:
            _git(
                [
                    "-c", "protocol.file.allow=always",
                    "submodule", "add",
                    f"file://{self.subrepo}",
                    "submod",
                ],
                str(self.repo),
            )
            _git(["commit", "-m", "add submod"], str(self.repo))
            return True
        except subprocess.CalledProcessError:
            return False

    def test_submodule_tracked_env_detected(self):
        if not self._try_add_submodule():
            self.skipTest("git submodule add unsupported in this env")
        rules = load_patterns(self.patterns_file)
        result = find_sensitive_files(str(self.repo), rules)
        paths = {r["path"] for r in result}
        self.assertIn("submod/.env", paths)

    def test_submodule_untracked_not_detected(self):
        """submodule 内 untracked は範囲外 (README 既知制限)。"""
        if not self._try_add_submodule():
            self.skipTest("git submodule add unsupported in this env")
        # submod 内 working copy に untracked ファイルを置く
        submod_work = self.repo / "submod"
        (submod_work / ".env.untracked").write_text("X=1\n")
        rules = load_patterns(self.patterns_file)
        result = find_sensitive_files(str(self.repo), rules)
        paths = {r["path"] for r in result}
        self.assertNotIn("submod/.env.untracked", paths)


class TestNestedSubmoduleGuidancePaths(BaseWithTmpRepo):
    """P2-1 回帰: ネストした submodule (repo -> vendor -> vendor/deep) で
    ``submodule_paths`` / ``in_submodule`` が実際に `git rm --cached` の効く
    ディレクトリ (= 最も深い submodule) を返すこと。

    修正前は ``git ls-files --stage -z`` を cwd 直下でしか呼ばないため
    ``vendor/deep`` (孫 submodule) が集合に入らず、``in_submodule`` は
    ``vendor/deep/.env`` に対して ``vendor`` (親 repo からの `git rm --cached`
    が効かない、実際には無意味な案内) を返していた。
    """

    def setUp(self):
        super().setUp()
        self.leaf = Path(self.tmp) / "leafrepo"
        self.leaf.mkdir()
        _init_repo(str(self.leaf))
        (self.leaf / ".env").write_text("LEAF_SECRET=v\n")
        _git(["add", ".env"], str(self.leaf))
        _git(["commit", "-m", "add env"], str(self.leaf))

        self.mid = Path(self.tmp) / "midrepo"
        self.mid.mkdir()
        _init_repo(str(self.mid))
        (self.mid / "README.md").write_text("# mid\n")
        _git(["add", "README.md"], str(self.mid))
        _git(["commit", "-m", "init"], str(self.mid))

    def _try_add_nested_submodules(self, init_nested: bool = False) -> bool:
        """midrepo に leafrepo を `deep` として、repo に midrepo を `vendor`
        として登録する。``init_nested`` なら ``submodule update --init
        --recursive`` まで行い ``vendor/deep/.env`` を実ファイルとして展開する
        (gitlink だけなら ``submodule_paths`` の検証に十分で init 不要)。
        """
        try:
            _git(
                [
                    "-c", "protocol.file.allow=always",
                    "submodule", "add", f"file://{self.leaf}", "deep",
                ],
                str(self.mid),
            )
            _git(["commit", "-m", "add deep submodule"], str(self.mid))
            _git(
                [
                    "-c", "protocol.file.allow=always",
                    "submodule", "add", f"file://{self.mid}", "vendor",
                ],
                str(self.repo),
            )
            _git(["commit", "-m", "add vendor submodule"], str(self.repo))
            if init_nested:
                _git(
                    [
                        "-c", "protocol.file.allow=always",
                        "submodule", "update", "--init", "--recursive",
                    ],
                    str(self.repo),
                )
            return True
        except subprocess.CalledProcessError:
            return False

    def test_submodule_paths_includes_nested_gitlink(self):
        if not self._try_add_nested_submodules():
            self.skipTest("git submodule add unsupported in this env")
        paths = submodule_paths(str(self.repo))
        self.assertEqual(paths, {"vendor", "vendor/deep"})

    def test_in_submodule_returns_longest_match_for_nested_file(self):
        if not self._try_add_nested_submodules():
            self.skipTest("git submodule add unsupported in this env")
        paths = submodule_paths(str(self.repo))
        self.assertEqual(
            in_submodule("vendor/deep/.env", paths), "vendor/deep"
        )
        # vendor 直下のファイルは vendor (deep ではない) が返ること
        self.assertEqual(in_submodule("vendor/README.md", paths), "vendor")

    def test_symlinked_submodule_cycle_terminates_without_recursion_error(self):
        """壊れた/悪意ある submodule 構成が symlink で祖先を指す場合の防御
        (``_visited``) が実際に無限再帰を止めること。

        ``vendor/deep`` の checkout を ``vendor`` 自身への symlink に差し
        替える (git の index 上は ``deep`` が gitlink のまま変わらない)。
        ``os.path.realpath(vendor/deep)`` は ``os.path.realpath(vendor)``
        と一致し、``vendor`` は先行する再帰で既に visited 済みのため、
        ``submodule_paths`` はここで安全に止まる (RecursionError にならず、
        余分な要素も混入しない)。
        """
        import shutil

        if not self._try_add_nested_submodules(init_nested=True):
            self.skipTest("git submodule add unsupported in this env")
        vendor_dir = self.repo / "vendor"
        deep_dir = vendor_dir / "deep"
        shutil.rmtree(deep_dir)
        os.symlink(str(vendor_dir), str(deep_dir))
        paths = submodule_paths(str(self.repo))
        # 循環を検出して安全に止まり、素直な結果だけを返す (無限再帰も
        # 「vendor/deep/./」のような不正な要素の混入もしない)。
        self.assertEqual(paths, {"vendor", "vendor/deep"})

    def test_nested_submodule_tracked_env_detected_when_initialized(self):
        # 検出側 (--recurse-submodules) はネストも元々拾える前提の確認
        # (P2-1 は「案内先」のバグであり「検出漏れ」ではない)。
        if not self._try_add_nested_submodules(init_nested=True):
            self.skipTest("git submodule add unsupported in this env")
        rules = load_patterns(self.patterns_file)
        result = find_sensitive_files(str(self.repo), rules)
        paths = {r["path"] for r in result}
        self.assertIn("vendor/deep/.env", paths)


class TestInSubmoduleExactMatch(unittest.TestCase):
    """``in_submodule`` の純関数としての検査 (repo は要らない)。ネストした
    submodule の実 repo で見る検査は ``TestNestedSubmoduleGuidancePaths``。"""

    def test_in_submodule_excludes_exact_match_gitlink_itself(self):
        """P2-3 回帰 (外部レビュー R3, checker.py:273): submodule の gitlink
        自身 (``path`` が submodule path と完全一致) は submodule 配下では
        なく**親 repo の index が持つエントリ**。未初期化 submodule では
        ``git ls-files --recurse-submodules`` が再帰できず、gitlink の path
        をそのまま tracked entry として返すため、submodule のマウント名が
        機密パターンに一致すると (例: ``.env``) この完全一致が発生する。
        gitlink の実体は親 index にあるので `git rm --cached` は親から
        直接効き、submodule 配下扱い (空の未初期化ディレクトリへの `cd` 案内)
        にしてはならない。
        """
        self.assertIsNone(in_submodule(".env", {".env"}))
        # 兄弟 submodule (prefix ではない別名) にも誤って一致しないこと
        self.assertIsNone(in_submodule(".env", {".env", "vendor"}))
        # prefix 一致 (submodule 配下の実ファイル) は従来どおり検出すること
        self.assertEqual(in_submodule(".env/leaf.txt", {".env"}), ".env")
        # ネストした未初期化 submodule (vendor は初期化済み、vendor/deep は
        # 未初期化) でも同じ完全一致が起きる。gitlink "vendor/deep" は
        # vendor/deep 自身の index ではなく vendor の index が持つため、
        # 完全一致を除外した上で prefix 一致に回すと正しく "vendor" (深い方
        # ではなく実際の所有者) に解決されることを固定する
        self.assertEqual(
            in_submodule("vendor/deep", {"vendor", "vendor/deep"}), "vendor"
        )


class TestParsePatternsText(unittest.TestCase):
    def test_parse_mixed(self):
        text = "*.pem\n# comment\n\n!*.pub\n  !*.sample\n"
        self.assertEqual(
            _parse_patterns_text(text),
            [("*.pem", False), ("*.pub", True), ("*.sample", True)],
        )

    def test_parse_empty(self):
        self.assertEqual(_parse_patterns_text(""), [])
        self.assertEqual(_parse_patterns_text("\n\n# only comments\n"), [])



class TestGitOutputIsDecodedAsUtf8(HermeticGitTestCase):
    """git の出力は locale に依らず UTF-8 で decode する (0.34.1)。

    ``subprocess.run(text=True)`` は ``locale.getpreferredencoding(False)`` で
    decode するため、Windows の既定 (cp1252) では ``ls-files -z`` が返す UTF-8 の
    パスが別の文字列に化ける (``秘密`` → ``ç§˜å¯†``) か、未定義バイトで
    ``UnicodeDecodeError`` になる。前者は「そのパスは無い」= 見逃し、後者は
    hook 全体の内部エラー。git は ``-z`` では quote せず生バイトを返すので、
    decode 側で UTF-8 を固定すればよい。``locale`` を patch して cp1252 を模擬する
    (``TextIOWrapper`` の既定 encoding はこの関数を経由する)。
    """

    def setUp(self):
        super().setUp()
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(lambda: __import__("shutil").rmtree(self.tmp, ignore_errors=True))
        # 既定の除外ファイル ($XDG_CONFIG_HOME/git/ignore、未設定なら $HOME/.config/git/ignore) は
        # GIT_CONFIG_GLOBAL では外れない。そこに .env があると、hook の ls-files から未追跡の .env が
        # 消える。self.tmp 自体が repo なので、HOME は repo の外の tmp に置く
        home = tempfile.mkdtemp()
        self.addCleanup(lambda: __import__("shutil").rmtree(home, ignore_errors=True))
        patcher = mock.patch.dict(
            os.environ, {"HOME": home, "USERPROFILE": home, "XDG_CONFIG_HOME": os.path.join(home, "xdg")}
        )
        patcher.start()
        self.addCleanup(patcher.stop)
        _init_repo(self.tmp)
        (Path(self.tmp) / "秘密").mkdir()
        (Path(self.tmp) / "秘密" / ".env").write_text("K=v\n", encoding="utf-8")

    def _cp1252_locale(self):
        import locale
        patches = [mock.patch.object(locale, "getpreferredencoding", return_value="cp1252")]
        if hasattr(locale, "getencoding"):  # 3.11+
            patches.append(mock.patch.object(locale, "getencoding", return_value="cp1252"))
        return patches

    def test_untracked_path_with_non_ascii_dir_survives_cp1252_locale(self):
        patches = self._cp1252_locale()
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        rules = [(".env", False)]
        found = find_sensitive_files(self.tmp, rules)
        paths = {entry["path"] for entry in found}
        self.assertIn("秘密/.env", paths, msg=f"文字化けせずに報告されること: {found!r}")

    def test_run_git_raw_pins_utf8(self):
        """mutation ガード: decode 指定を外すと落ちる。"""
        from checker import _run_git_raw
        with mock.patch("checker.subprocess.run") as run:
            run.return_value = subprocess.CompletedProcess(
                args=["git"], returncode=0, stdout="", stderr=""
            )
            _run_git_raw(["status"], self.tmp)
        self.assertEqual(run.call_args.kwargs.get("encoding"), "utf-8")
        self.assertEqual(run.call_args.kwargs.get("errors"), "surrogateescape")

    def test_non_utf8_path_bytes_are_kept_distinct(self):
        """UTF-8 でないパスのバイトを潰さない (外部レビューの指摘)。

        POSIX のファイル名は UTF-8 の保証が無い。``replace`` だと
        ``bad-\\xff/.env`` と ``bad-\\xfe/.env`` が同じ ``bad-\\ufffd/.env`` に潰れる。
        macOS (APFS) はそういう名前のファイルを作れないので、git の代わりに
        生バイトを NUL 区切りで出す子プロセスを差し込み、**実際の decode 経路**
        (``subprocess.run`` の encoding / errors) を通す。
        """
        import sys as _sys
        from checker import _run_git_nul
        real_run = subprocess.run
        payload = "import sys; sys.stdout.buffer.write(b'bad-\\xff/.env\\0bad-\\xfe/.env\\0')"

        def fake_git(cmd, **kwargs):
            return real_run([_sys.executable, "-c", payload], **kwargs)

        with mock.patch("checker.subprocess.run", side_effect=fake_git):
            items = _run_git_nul(["ls-files", "-z"], self.tmp)
        self.assertEqual(len(set(items)), 2, f"別のパスが同じ文字列に潰れた: {items!r}")
        # ``os.fsencode`` は Windows では surrogatepass で別のバイトになるため、
        # hook と同じ ``surrogateescape`` で明示的に戻す
        self.assertEqual(
            sorted(i.encode("utf-8", "surrogateescape") for i in items),
            [b"bad-\xfe/.env", b"bad-\xff/.env"],
            "元のバイト列に戻せない",
        )

    def test_ack_digests_of_non_utf8_paths_do_not_collide(self):
        """片方を ack したら他方が黙る、が起きないこと。encode で落ちないこと。"""
        from stop_ack import digest_entries
        # ``os.fsdecode`` は Windows では strict 相当で落ちるため明示的に作る
        a = b"bad-\xff/.env".decode("utf-8", "surrogateescape")
        b = b"bad-\xfe/.env".decode("utf-8", "surrogateescape")
        digests = digest_entries(
            [{"path": a, "status": "untracked"}, {"path": b, "status": "untracked"}],
            scope=self.tmp,
        )
        self.assertEqual(len(digests), 2)


if __name__ == "__main__":
    unittest.main()
