"""Stop hook のターンスコープ化に対する受け入れ基準テスト (end-to-end)。

実際の git repo と隔離 TMPDIR を使い、cursor.review() だけをモックする。
各テストは README / 改修依頼の受け入れ基準 1 項目に対応する。
"""
from __future__ import annotations

import json
import os
import time
import unittest
from unittest import mock

import _testutil
from _testutil import HookTestCase

SESSION_A = "sess-aaaa"
SESSION_B = "sess-bbbb"


class TestNoEditsNoReview(HookTestCase):
    """編集 0 件のターンで Stop が走っても cursor が起動しない。"""

    def test_clean_turn_skips_review(self):
        self.stop(SESSION_A, "REVIEW_CLEAN")
        self.assertNotReviewed()

    def test_dirty_worktree_but_no_session_edit_skips_review(self):
        # 作業ツリーは汚れているが、このセッションは一行も編集していない
        _testutil.write(self.repo, "seed.txt", "alpha\nCHANGED\ngamma\n")
        self.stop(SESSION_A, "REVIEW_CLEAN")
        self.assertNotReviewed()


class TestSessionIsolation(HookTestCase):
    """セッション A の編集がセッション B のレビュー対象に入らない。"""

    def test_only_own_edits_are_reviewed(self):
        self.edit(SESSION_A, "a.txt", "from A\n")
        self.edit(SESSION_B, "b.txt", "from B\n")

        self.stop(SESSION_B, "REVIEW_CLEAN")
        self.assertReviewed("b.txt")
        self.assertNotIn("a.txt", self.review_calls[0])

    def test_session_with_no_edits_skips_while_other_has_edits(self):
        self.edit(SESSION_A, "a.txt", "from A\n")
        self.stop(SESSION_B, "REVIEW_CLEAN")
        self.assertNotReviewed()


class TestReviewedPathsAreNotRepeated(HookTestCase):
    """REVIEW_CLEAN の後、同じファイルが次ターンで再レビューされない。"""

    def test_clean_then_idle_turn(self):
        self.edit(SESSION_A, "a.txt", "v1\n")
        self.stop(SESSION_A, "REVIEW_CLEAN")
        self.assertReviewed("a.txt")

        self.stop(SESSION_A, "REVIEW_CLEAN")
        self.assertNotReviewed()

    def test_touched_again_without_content_change(self):
        """同じ内容で書き直しただけなら (diff hash 不変) 再レビューしない。"""
        self.edit(SESSION_A, "a.txt", "v1\n")
        self.stop(SESSION_A, "REVIEW_CLEAN")
        self.assertReviewed("a.txt")

        self.edit(SESSION_A, "a.txt", "v1\n")
        self.stop(SESSION_A, "REVIEW_CLEAN")
        self.assertNotReviewed()

    def test_real_change_is_reviewed_again(self):
        self.edit(SESSION_A, "a.txt", "v1\n")
        self.stop(SESSION_A, "REVIEW_CLEAN")
        self.edit(SESSION_A, "a.txt", "v2\n")
        self.stop(SESSION_A, "REVIEW_CLEAN")
        self.assertReviewed("a.txt")

    def test_block_result_also_marks_reviewed(self):
        self.edit(SESSION_A, "a.txt", "v1\n")
        output = self.stop(SESSION_A, "1. **直接影響** — 何か壊れる")
        self.assertBlocked(output)
        self.assertReviewed("a.txt")

        self.stop(SESSION_A, "REVIEW_CLEAN")
        self.assertNotReviewed()


class TestFencedCleanSentinel(HookTestCase):
    """コードフェンス付き REVIEW_CLEAN (+ 前置き 1 文) を指摘扱いして Stop を block しない。"""

    REAL_WORLD_CLEAN = "critical 指摘はない\n\n```\nREVIEW_CLEAN\n```\n"

    def test_fenced_clean_does_not_block_and_marks_reviewed(self):
        self.edit(SESSION_A, "a.txt", "v1\n")
        output = self.stop(SESSION_A, self.REAL_WORLD_CLEAN)
        self.assertIn("指摘なし", self.assertNotBlocked(output), "clean なのに block している")
        self.assertReviewed("a.txt")

        # レビュー済みとして確定し、次ターンで同じ差分を再レビューしない
        self.stop(SESSION_A, "REVIEW_CLEAN")
        self.assertNotReviewed()
        self.assertEqual(self.pending(SESSION_A), [])

    def test_sentinel_followed_by_findings_still_blocks(self):
        self.edit(SESSION_A, "a.txt", "v1\n")
        output = self.stop(SESSION_A, "```\nREVIEW_CLEAN\n```\n\n1. **直接影響** — 実は壊れる")
        self.assertBlocked(output)


class TestCursorFailureRestoresPaths(HookTestCase):
    """cursor 失敗の後、同じファイルが次ターンで再レビューされる。"""

    def test_failure_then_retry(self):
        self.edit(SESSION_A, "a.txt", "v1\n")
        self.stop(SESSION_A, None)  # cursor.review() が None = 失敗
        self.assertReviewed("a.txt")

        self.stop(SESSION_A, "REVIEW_CLEAN")
        self.assertReviewed("a.txt")

    def test_failure_keeps_path_pending(self):
        self.edit(SESSION_A, "a.txt", "v1\n")
        self.stop(SESSION_A, None)
        self.assertIn(
            os.path.join(self.repo, "a.txt"),
            self.pending(SESSION_A),
            "cursor 失敗時はパスが pending に戻っていること",
        )


class TestInFlightRecovery(HookTestCase):
    """Stop が in-flight 遷移後に kill されても TTL 経過後に再レビューされる。"""

    def _state_file(self, session_id: str) -> str:
        return os.path.join(
            self.tmpdir, "post-implementation-review", "state", f"{session_id}.json"
        )

    def test_expired_in_flight_is_reclaimed(self):
        self.edit(SESSION_A, "a.txt", "v1\n")

        # Stop が claim した直後に kill された状況を作る
        claim = self.state.claim_pending(SESSION_A)
        self.assertIsNotNone(claim)
        self.assertEqual(self.pending(SESSION_A), [])

        # TTL 未満なら回収されない (走行中のレビューを横取りしない)
        self.stop(SESSION_A, "REVIEW_CLEAN")
        self.assertNotReviewed()

        # claim 時刻を TTL 超過まで巻き戻す
        path = self._state_file(SESSION_A)
        with open(path) as f:
            data = json.load(f)
        for entry in data["in_flight"].values():
            entry["at"] = time.time() - self.state.IN_FLIGHT_TTL_SEC - 60
        with open(path, "w") as f:
            json.dump(data, f)

        self.stop(SESSION_A, "REVIEW_CLEAN")
        self.assertReviewed("a.txt")


class TestBashAttribution(HookTestCase):
    """sed -i など Bash 経由でファイルを変更したターンでもレビューが走る。"""

    def test_sed_on_already_dirty_file(self):
        """**すでに HEAD から変更済み**のファイルを同一サイズで書き換えるケース。

        この条件では `git status --porcelain` の行が前後とも ` M seed.txt` のまま
        変わらないため、行集合の比較では検出できない。size も不変なので、
        mtime_ns まで見て初めて拾える。
        """
        seed = os.path.join(self.repo, "seed.txt")
        with open(seed, "w") as f:
            f.write("alpha\nbeta\nGAMMA\n")  # hook 外で dirty にしておく

        def mutate():
            # 実 hook のプロセス起動間隔 (~50ms) を模す。粗い時刻粒度の FS でも
            # mtime が確実に進むようにするための待ち。
            time.sleep(0.02)
            with open(seed, "w") as f:
                f.write("alpha\nBETA\nGAMMA\n")  # 同一バイト数

        self.bash(SESSION_A, "tu_sed", mutate)

        self.assertIn(seed, self.pending(SESSION_A))
        self.stop(SESSION_A, "REVIEW_CLEAN")
        self.assertReviewed("seed.txt")

    def test_bash_created_file(self):
        def mutate():
            _testutil.write(self.repo, "generated.txt", "made by bash\n")

        self.bash(SESSION_A, "tu_gen", mutate)
        self.stop(SESSION_A, "REVIEW_CLEAN")
        self.assertReviewed("generated.txt")

    def test_bash_without_changes_does_not_trigger_review(self):
        self.bash(SESSION_A, "tu_noop", lambda: None)
        self.stop(SESSION_A, "REVIEW_CLEAN")
        self.assertNotReviewed()

    def test_bash_tracking_can_be_disabled(self):
        os.environ["EXTERNAL_AI_POST_REVIEW_BASH_TRACKING"] = "0"

        def mutate():
            _testutil.write(self.repo, "generated.txt", "made by bash\n")

        self.bash(SESSION_A, "tu_gen", mutate)
        self.assertEqual(self.pending(SESSION_A), [])


class TestBashSnapshotFailure(HookTestCase):
    """git status 失敗時に空/不完全な snapshot を {} として保存し、
    作業ツリー全体を誤ってこのセッションの変更と帰属させないこと。"""

    def _bash_payload(self, session_id: str, tool_use_id: str) -> dict:
        return {
            "session_id": session_id,
            "cwd": self.repo,
            "tool_name": "Bash",
            "tool_use_id": tool_use_id,
            "tool_input": {"command": "mutate"},
        }

    def test_pre_snapshot_failure_does_not_attribute_unrelated_dirty_files(self):
        # このセッションの Bash が起こしたのではない「他の変更」を用意しておく
        _testutil.write(self.repo, "unrelated.txt", "someone else's change\n")
        payload = self._bash_payload(SESSION_A, "tu_fail_pre")

        with mock.patch.object(self.gitscan, "status_snapshot", return_value=None):
            self.run_hook("pre-tool", payload)  # git status 失敗 (timeout 等) を模す

        self.run_hook("post-tool", payload)  # post 側は通常どおり動く想定

        self.assertEqual(
            self.pending(SESSION_A),
            [],
            "pre スナップショット失敗時に作業ツリー全体を pending に積んではいけない",
        )

    def test_post_snapshot_failure_does_not_attribute_unrelated_dirty_files(self):
        _testutil.write(self.repo, "unrelated.txt", "someone else's change\n")
        payload = self._bash_payload(SESSION_A, "tu_fail_post")

        self.run_hook("pre-tool", payload)  # pre 側は通常どおり成功させる

        with mock.patch.object(self.gitscan, "status_snapshot", return_value=None):
            self.run_hook("post-tool", payload)  # git status 失敗 (timeout 等) を模す

        self.assertEqual(
            self.pending(SESSION_A),
            [],
            "post スナップショット失敗時に pre 全件を pending に積んではいけない",
        )

    def test_pre_snapshot_failure_writes_no_snapshot_file(self):
        """失敗時は null を書くのではなく、そもそも status のファイルを作らない。

        0.12.0 で commit 検出用の reflog スナップショットが同じ `bashsnap/` 配下に
        増えた。**status とは失敗条件が独立**にしてあるので、`git status` が諦めても
        reflog 側は保存される (巨大な作業ツリーで commit レビューまで止めないため)。
        見たいのは「status 側の残骸を作らない」ことなので、ディレクトリの有無ではなく
        置かれているファイルの集合で判定する。
        """
        payload = self._bash_payload(SESSION_A, "tu_fail_pre2")
        with mock.patch.object(self.gitscan, "status_snapshot", return_value=None):
            self.run_hook("pre-tool", payload)
        snapshot_dir = os.path.join(self.tmpdir, "post-implementation-review", "bashsnap")
        self.assertFalse(
            os.path.exists(self.state._bash_snapshot_path(SESSION_A, "tu_fail_pre2")),
            "snapshot 失敗時に status のファイルを作ってはいけない",
        )
        leftovers = sorted(os.listdir(snapshot_dir)) if os.path.exists(snapshot_dir) else []
        self.assertEqual(
            leftovers,
            [os.path.basename(self.state._bash_reflog_path(SESSION_A, "tu_fail_pre2"))],
            "bashsnap に置いてよいのは commit 検出用の reflog スナップショットだけ",
        )


class TestOverflowCarryOver(HookTestCase):
    """1 回のレビュー上限を超えたパスを黙って捨てず、次ターンでレビューする。"""

    def test_leftover_paths_are_reviewed_next_turn(self):
        self.entry.MAX_REVIEW_PATHS = 2
        for i in range(5):
            self.edit(SESSION_A, f"f{i}.txt", f"content {i}\n")

        self.stop(SESSION_A, "REVIEW_CLEAN")
        first = self.review_calls[0]
        reviewed_first = {f"f{i}.txt" for i in range(5) if f"f{i}.txt" in first}
        self.assertEqual(len(reviewed_first), 2)

        seen = set(reviewed_first)
        for _ in range(3):
            self.stop(SESSION_A, "REVIEW_CLEAN")
            if not self.review_calls:
                break
            seen |= {f"f{i}.txt" for i in range(5) if f"f{i}.txt" in self.review_calls[0]}

        self.assertEqual(
            seen,
            {f"f{i}.txt" for i in range(5)},
            "上限超過分が捨てられず、後続ターンで全てレビューされること",
        )


class TestCursorSerialization(HookTestCase):
    """2 セッションが同時に編集したターンで cursor agent が同時に 2 つ起動しない。"""

    def test_second_session_skips_while_lock_held(self):
        self.edit(SESSION_A, "a.txt", "from A\n")
        self.edit(SESSION_B, "b.txt", "from B\n")

        with self.state.cursor_lock(self.repo) as acquired:
            self.assertTrue(acquired)
            self.stop(SESSION_B, "REVIEW_CLEAN")
            self.assertNotReviewed()

        # ロックを保持している間に pending が消費されていないこと
        self.assertIn(os.path.join(self.repo, "b.txt"), self.pending(SESSION_B))

        self.stop(SESSION_B, "REVIEW_CLEAN")
        self.assertReviewed("b.txt")

    def test_lock_is_per_worktree(self):
        other = _testutil.init_repo(os.path.join(self._tmp.name, "other"))
        with self.state.cursor_lock(self.repo) as first:
            self.assertTrue(first)
            with self.state.cursor_lock(other) as second:
                self.assertTrue(second, "別作業ツリーは互いにブロックしない")


class TestUntrackedOnly(HookTestCase):
    """未追跡ファイルのみを新規作成したケースでもレビューが走る。"""

    def test_new_file_only(self):
        self.edit(SESSION_A, "brand_new.txt", "hello\n")
        self.stop(SESSION_A, "REVIEW_CLEAN")
        self.assertReviewed("brand_new.txt", "hello")


class TestOutsideWorktree(HookTestCase):
    """作業ツリー外の絶対パスは対象から除外される。"""

    def test_outside_path_alone_skips_review(self):
        outside = os.path.join(self._tmp.name, "outside.txt")
        with open(outside, "w") as f:
            f.write("not in repo\n")
        self.run_hook(
            "post-tool",
            {
                "session_id": SESSION_A,
                "cwd": self.repo,
                "tool_name": "Write",
                "tool_use_id": "tu_outside",
                "tool_input": {"file_path": outside},
            },
        )
        self.stop(SESSION_A, "REVIEW_CLEAN")
        self.assertNotReviewed()

    def test_outside_path_is_dropped_not_restored(self):
        outside = os.path.join(self._tmp.name, "outside.txt")
        with open(outside, "w") as f:
            f.write("not in repo\n")
        self.run_hook(
            "post-tool",
            {
                "session_id": SESSION_A,
                "cwd": self.repo,
                "tool_name": "Write",
                "tool_use_id": "tu_outside",
                "tool_input": {"file_path": outside},
            },
        )
        self.edit(SESSION_A, "a.txt", "v1\n")
        self.stop(SESSION_A, "REVIEW_CLEAN")

        self.assertReviewed("a.txt")
        self.assertNotIn("outside.txt", self.review_calls[0])
        self.assertEqual(self.pending(SESSION_A), [], "ツリー外パスが残り続けないこと")


class TestNestedWorktree(HookTestCase):
    """root 配下の**入れ子の作業ツリー / git リポジトリ**の中のファイルは対象外。

    cwd が外側の checkout のセッション (非隔離サブエージェントを含む) が、
    `<root>/.claude/worktrees/<name>/...` の中のファイルを Write / Edit で編集すると
    絶対パスがそのまま pending に積まれる。root 基準の `git diff HEAD -- <rel>` は
    別リポジトリの中身なので**必ず空**になり、毎ターン「差分が空で取得できません
    でした (commit 済みの可能性)」を出し続けていた (内容は送っていない)。

    作業ツリー外の絶対パスと同じ扱い = 送らない・戻さない・通知しない・pending から消す。
    """

    def _assert_dropped_quietly(self, rel: str) -> None:
        self.edit(SESSION_A, rel, "written from the outer session\n")
        self.assertNotEqual(self.pending(SESSION_A), [], "前提: pending に積まれている")
        output = self.stop(SESSION_A, "REVIEW_CLEAN")
        self.assertNotReviewed()
        notice = self.assertNotBlocked(output)
        self.assertNotIn("取得できませんでした", notice)
        self.assertNotIn(os.path.basename(rel), notice, "通知にファイル名を出さない")
        self.assertEqual(self.pending(SESSION_A), [], "pending に残り続けないこと")

    def test_linked_worktree_under_root_is_ignored(self):
        """`git worktree add` で作った linked worktree (`.git` は**ファイル**)。"""
        inner = os.path.join(self.repo, ".claude", "worktrees", "wt")
        os.makedirs(os.path.dirname(inner), exist_ok=True)
        _testutil.git(self.repo, "worktree", "add", "-q", "-b", "side", inner)
        self.assertTrue(
            os.path.isfile(os.path.join(inner, ".git")), "前提: linked worktree の .git はファイル"
        )
        self._assert_dropped_quietly(".claude/worktrees/wt/inner.txt")

    def test_nested_repository_under_root_is_ignored(self):
        """サブディレクトリで `git init` した入れ子 repo (`.git` はディレクトリ)。"""
        inner = os.path.join(self.repo, "vendor", "embedded")
        os.makedirs(inner)
        _testutil.git(inner, "init", "-q")
        self.assertTrue(os.path.isdir(os.path.join(inner, ".git")))
        self._assert_dropped_quietly("vendor/embedded/inner.txt")

    def test_submodule_contents_are_dropped(self):
        """`git submodule add` した submodule (`.git` は**ファイル**)。

        0.11.0 は submodule 内のパスを「差分が空で取得できませんでした」と通知して
        いた。0.12.0 は入れ子の作業ツリーと同じ判定で落ちるので通知も出ない
        (マージ前レビューの指摘で docs に明記した第 3 の形)。
        """
        upstream = os.path.join(self._tmp.name, "sub-upstream")
        _testutil.init_repo(upstream)  # 初期 commit + user.name/email (CI には既定の identity が無い)
        _testutil.git(
            self.repo, "-c", "protocol.file.allow=always",
            "submodule", "add", "-q", upstream, "sub",
        )
        self.assertTrue(
            os.path.isfile(os.path.join(self.repo, "sub", ".git")),
            "前提: submodule の .git はファイル",
        )
        self._assert_dropped_quietly("sub/lib.py")

    def test_symlinked_path_into_a_nested_repository_is_ignored(self):
        """root 配下の symlink 経由で入れ子 repo に入るパスも落とす。

        `to_relative` が realpath で実体側に解決するので、判定は実体のパスで行われる
        (`linked/inner.txt` → `vendor/embedded/inner.txt`)。link 名のままだと
        `.git` を持つ親が見つからず素通りする。
        """
        inner = os.path.join(self.repo, "vendor", "embedded")
        os.makedirs(inner)
        _testutil.git(inner, "init", "-q")
        os.symlink(os.path.join("vendor", "embedded"), os.path.join(self.repo, "linked"))
        self._assert_dropped_quietly("linked/inner.txt")

    def test_ordinary_paths_are_unaffected(self):
        """`.git` に似た名前のディレクトリ / root 直下のファイルは従来どおり。

        判定は「親ディレクトリに `.git` が**在る**か」なので、`docs/.github/` のような
        名前は当たらない。root 自身の `.git` も見ない (見ると全パスが落ちる)。
        """
        self.edit(SESSION_A, "docs/.github/workflows/ci.yml", "name: ci\n")
        self.edit(SESSION_A, "top.txt", "at the root\n")
        self.stop(SESSION_A, "REVIEW_CLEAN")
        self.assertReviewed("ci.yml", "top.txt")


def _parse_output(output: str) -> dict:
    return json.loads(output) if output else {}


class TestExclusion(HookTestCase):
    """機密・非コードファイルの差分を外部 AI に送らない。除外は恒久で通知を出す。"""

    SECRET = "API_KEY=sk-live-DO-NOT-SEND\n"

    def test_secret_file_alone_is_not_reviewed_and_not_kept(self):
        self.edit(SESSION_A, ".env", self.SECRET)
        output = self.stop(SESSION_A, "REVIEW_CLEAN")

        self.assertNotReviewed()
        self.assertEqual(self.pending(SESSION_A), [], "除外は恒久 (pending に戻さない)")
        parsed = _parse_output(output)
        self.assertNotIn("decision", parsed)
        self.assertNotIn("hookSpecificOutput", parsed)
        self.assertIn("1 ファイルを外部 AI レビューから除外", parsed["systemMessage"])
        self.assertIn(".env (既定除外: .env)", parsed["systemMessage"])
        self.assertNotIn("sk-live", parsed["systemMessage"], "内容は通知にも出さない")
        self.assertIn("除外", self.last_stderr)

    def test_secret_is_dropped_while_code_is_reviewed(self):
        self.edit(SESSION_A, "certs/server.pem", "-----BEGIN PRIVATE KEY-----\nXYZ\n")
        self.edit(SESSION_A, "a.py", "print('hi')\n")
        output = self.stop(SESSION_A, "REVIEW_CLEAN")

        self.assertReviewed("a.py")
        diff = self.review_calls[0]
        self.assertNotIn("server.pem", diff)
        self.assertNotIn("PRIVATE KEY", diff)
        self.assertIn("certs/server.pem (既定除外: *.pem)", _parse_output(output)["systemMessage"])

        # 次ターンでも再掲されない (reviewed にも pending にも無い)
        self.stop(SESSION_A, "REVIEW_CLEAN")
        self.assertNotReviewed()
        self.assertEqual(self.pending(SESSION_A), [])

    def test_block_output_carries_both_decision_and_notice(self):
        self.edit(SESSION_A, ".env", self.SECRET)
        self.edit(SESSION_A, "a.py", "v1\n")
        parsed = self.assertBlocked(self.stop(SESSION_A, "1. **直接影響** — 何か壊れる"))
        self.assertIn("直接影響", parsed["reason"])
        self.assertIn(".env", parsed["systemMessage"])

    def test_no_notice_when_nothing_is_excluded(self):
        self.edit(SESSION_A, "a.py", "v1\n")
        message = self.assertNotBlocked(self.stop(SESSION_A, "REVIEW_CLEAN"))
        self.assertNotIn("除外", message, "何も除外していないのに除外通知が出ている")

    def test_env_glob_excludes_documents(self):
        os.environ[self.entry.exclusion.ENV_EXCLUDE] = "docs/, *.csv"
        self.edit(SESSION_A, "docs/meeting-notes.txt", "customer said ...\n")
        self.edit(SESSION_A, "data/rows.csv", "a,b\n")
        self.edit(SESSION_A, "a.py", "v1\n")
        output = self.stop(SESSION_A, "REVIEW_CLEAN")

        self.assertReviewed("a.py")
        self.assertNotIn("customer said", self.review_calls[0])
        self.assertNotIn("rows.csv", self.review_calls[0])
        message = _parse_output(output)["systemMessage"]
        self.assertIn("2 ファイルを外部 AI レビューから除外", message)
        self.assertIn("docs/meeting-notes.txt (EXTERNAL_AI_POST_REVIEW_EXCLUDE: docs/*)", message)

    def test_code_only_drops_markdown(self):
        os.environ[self.entry.exclusion.ENV_CODE_ONLY] = "1"
        self.edit(SESSION_A, "notes.md", "# private notes\n")
        self.edit(SESSION_A, "a.py", "v1\n")
        output = self.stop(SESSION_A, "REVIEW_CLEAN")

        self.assertReviewed("a.py")
        self.assertNotIn("private notes", self.review_calls[0])
        self.assertIn("notes.md (CODE_ONLY: .md)", _parse_output(output)["systemMessage"])

    def test_bash_created_secret_is_excluded_too(self):
        def mutate():
            _testutil.write(self.repo, ".env", self.SECRET)
            _testutil.write(self.repo, "generated.py", "x = 1\n")

        self.bash(SESSION_A, "tu_gen", mutate)
        self.stop(SESSION_A, "REVIEW_CLEAN")
        self.assertReviewed("generated.py")
        self.assertNotIn("sk-live", self.review_calls[0])

    def test_symlink_named_like_a_secret_is_excluded(self):
        os.makedirs(os.path.join(self.repo, "vault"))
        _testutil.write(self.repo, "vault/c.json", '{"token": "abc"}\n')
        link = os.path.join(self.repo, "credentials.json")
        os.symlink(os.path.join(self.repo, "vault", "c.json"), link)
        self.run_hook(
            "post-tool",
            {
                "session_id": SESSION_A,
                "cwd": self.repo,
                "tool_name": "Write",
                "tool_use_id": "tu_link",
                "tool_input": {"file_path": link},
            },
        )
        self.stop(SESSION_A, "REVIEW_CLEAN")
        self.assertNotReviewed()
        self.assertEqual(self.pending(SESSION_A), [])

    def test_edit_through_symlinked_credentials_directory_is_excluded(self):
        """Codex P1: `credentials/` → `ordinary/` の symlink 経由で編集しても外部に送らない。"""
        os.makedirs(os.path.join(self.repo, "ordinary"))
        _testutil.write(self.repo, "ordinary/data.json", '{"k": 1}\n')
        _testutil.git(self.repo, "add", "-A")
        _testutil.git(self.repo, "commit", "-qm", "data")
        os.symlink(os.path.join(self.repo, "ordinary"), os.path.join(self.repo, "credentials"))

        self.edit(SESSION_A, "credentials/data.json", '{"k": "sk-live-DO-NOT-SEND"}\n')
        self.edit(SESSION_A, "a.py", "v1\n")
        output = self.stop(SESSION_A, "REVIEW_CLEAN")

        self.assertReviewed("a.py")
        self.assertNotIn("sk-live", self.review_calls[0])
        self.assertNotIn("data.json", self.review_calls[0])
        message = _parse_output(output)["systemMessage"]
        self.assertIn('credentials/data.json (既定除外: 語 "credentials")', message)
        self.assertEqual(self.pending(SESSION_A), [])

    def _tracked_ordinary_with_credentials_link(self, track_link: bool) -> str:
        os.makedirs(os.path.join(self.repo, "ordinary"))
        target = _testutil.write(self.repo, "ordinary/data.json", '{"k": 1}\n')
        _testutil.git(self.repo, "add", "-A")
        _testutil.git(self.repo, "commit", "-qm", "data")
        os.symlink(os.path.join(self.repo, "ordinary"), os.path.join(self.repo, "credentials"))
        if track_link:
            _testutil.git(self.repo, "add", "-A")
            _testutil.git(self.repo, "commit", "-qm", "link")
        return target

    def _assert_bash_edit_via_real_path_is_excluded(self, track_link: bool) -> None:
        """Codex R2 P1: `sed -i credentials/data.json` の変更は `git status` では実体名
        `ordinary/data.json` でしか現れない。別名 `credentials/data.json` を生成して除外する。"""
        target = self._tracked_ordinary_with_credentials_link(track_link)

        def mutate():
            with open(target, "w") as f:
                f.write('{"k": "sk-live-DO-NOT-SEND"}\n')

        self.bash(SESSION_A, "tu_sed", mutate)
        self.assertEqual(self.pending(SESSION_A), [target], "claim には実体名しか入らない前提")
        self.edit(SESSION_A, "a.py", "v1\n")
        output = self.stop(SESSION_A, "REVIEW_CLEAN")

        self.assertReviewed("a.py")
        self.assertNotIn("sk-live", self.review_calls[0])
        self.assertNotIn("data.json", self.review_calls[0])
        self.assertIn(
            'credentials/data.json (既定除外: 語 "credentials")',
            _parse_output(output)["systemMessage"],
        )
        self.assertEqual(self.pending(SESSION_A), [])

    def test_bash_edit_via_real_path_is_excluded_by_tracked_symlink_alias(self):
        self._assert_bash_edit_via_real_path_is_excluded(track_link=True)

    def test_bash_edit_via_real_path_is_excluded_by_untracked_symlink_alias(self):
        self._assert_bash_edit_via_real_path_is_excluded(track_link=False)

    def test_bash_edit_without_any_symlink_is_reviewed_as_before(self):
        """symlink が無い repo では別名生成が何も変えない (挙動不変)。"""
        os.makedirs(os.path.join(self.repo, "ordinary"))
        target = _testutil.write(self.repo, "ordinary/data.json", '{"k": 1}\n')
        _testutil.git(self.repo, "add", "-A")
        _testutil.git(self.repo, "commit", "-qm", "data")

        def mutate():
            with open(target, "w") as f:
                f.write('{"k": 2}\n')

        self.bash(SESSION_A, "tu_sed", mutate)
        message = self.assertNotBlocked(self.stop(SESSION_A, "REVIEW_CLEAN"))
        self.assertNotIn("除外", message, "symlink が無いのに除外通知が出ている")
        self.assertReviewed("ordinary/data.json", '"k": 2')

    def test_stale_state_from_older_version_is_drained(self):
        """0.4.1 以前が pending に積んだ機密パスも、次の Stop で落ちて残り続けない。"""
        self.state.record_pending(SESSION_A, [os.path.join(self.repo, ".env")])
        _testutil.write(self.repo, ".env", self.SECRET)
        self.stop(SESSION_A, "REVIEW_CLEAN")
        self.assertNotReviewed()
        self.assertEqual(self.pending(SESSION_A), [])

    def test_excluded_paths_do_not_consume_review_slots(self):
        self.entry.MAX_REVIEW_PATHS = 2
        self.edit(SESSION_A, ".env", self.SECRET)
        self.edit(SESSION_A, "id_rsa", "key\n")
        self.edit(SESSION_A, "a.py", "v1\n")
        self.edit(SESSION_A, "b.py", "v1\n")
        self.stop(SESSION_A, "REVIEW_CLEAN")
        self.assertReviewed("a.py", "b.py")
        self.assertEqual(self.pending(SESSION_A), [], "除外分が枠を食って overflow していない")

    def test_negation_sends_code_under_a_credentials_directory(self):
        os.environ[self.entry.exclusion.ENV_EXCLUDE] = "!credentials-service/*"
        self.edit(SESSION_A, "credentials-service/main.go", "package main\n")
        self.edit(SESSION_A, "credentials.json", '{"k": "sk-live-DO-NOT-SEND"}\n')
        self.stop(SESSION_A, "REVIEW_CLEAN")
        self.assertReviewed("credentials-service/main.go")
        self.assertNotIn("sk-live", self.review_calls[0])


class TestLiteralPathspecFlow(HookTestCase):
    """L2 P1: glob に見えるファイル名で別セッションの編集が混入しない / 旧 state の glob 風
    エントリで機密が漏れない。"""

    def test_glob_named_file_does_not_pull_in_other_sessions_edit(self):
        _testutil.write(self.repo, "app/[id]/page.tsx", "dynamic\n")
        _testutil.write(self.repo, "app/i/page.tsx", "static\n")
        _testutil.git(self.repo, "add", "-A")
        _testutil.git(self.repo, "commit", "-qm", "routes")

        self.edit(SESSION_A, "app/[id]/page.tsx", "dynamic v2\n")
        self.edit(SESSION_B, "app/i/page.tsx", "OTHER_SESSION_EDIT\n")
        self.stop(SESSION_A, "REVIEW_CLEAN")

        self.assertReviewed("app/[id]/page.tsx", "dynamic v2")
        self.assertNotIn("OTHER_SESSION_EDIT", self.review_calls[0])
        self.assertNotIn("app/i/page.tsx", self.review_calls[0])

    def test_glob_looking_stale_entry_does_not_leak_tracked_secret(self):
        _testutil.write(self.repo, ".env", "A=1\n")
        _testutil.git(self.repo, "add", "-A")
        _testutil.git(self.repo, "commit", "-qm", "env")
        _testutil.write(self.repo, ".env", "A=sk-live-LEAK\n")  # このセッションの編集ではない
        self.state.record_pending(SESSION_A, [os.path.join(self.repo, "[.]env")])

        self.stop(SESSION_A, "REVIEW_CLEAN")
        self.assertNotReviewed()
        self.assertEqual(self.pending(SESSION_A), [])


class TestByteBudgetFlow(HookTestCase):
    """40 KB を超える差分は塊に分けて送り、待ち時間の上限に収まらない塊だけを繰り越す (0.14.0)。

    塊に収まらないファイルは pending に戻り hash 未記録、巨大単一ファイルは truncated。
    """

    def _content(self, kib: int, seed: str = "x") -> str:
        return _testutil.content_kib(kib, seed)

    def stop_timed(self, session_id: str, results, seconds_per_review: float = 0.0) -> str:
        """1 回の送信ごとに Stop の時計を `seconds_per_review` 秒進めて Stop を起動する。

        `results` は送信順の `cursor.review()` の戻り値 (足りなければ最後の値を使い回す)。
        """
        clock = [0.0]
        calls: list[str] = []
        answers = list(results)

        def fake_review(diff_text: str, *, cwd: str | None = None):
            calls.append(diff_text)
            clock[0] += seconds_per_review
            return answers.pop(0) if len(answers) > 1 else answers[0]

        with mock.patch.object(self.entry, "_review_clock", side_effect=lambda: clock[0]), \
                mock.patch.object(self.cursor, "review", side_effect=fake_review):
            output = self.run_hook(
                "stop",
                {"session_id": session_id, "cwd": self.repo, "stop_hook_active": False},
            )
        self.review_calls = calls
        return output

    def reviewed(self, session_id: str) -> list[str]:
        state_path = os.path.join(
            self.tmpdir, "post-implementation-review", "state", f"{session_id}.json"
        )
        with open(state_path) as f:
            return sorted(os.path.basename(p) for p in json.load(f)["reviewed"])

    def test_files_beyond_40kb_are_sent_in_the_same_stop(self):
        """ticket bjk7: 2 つ目の塊を次の Stop まで待たせない。"""
        self.edit(SESSION_A, "a.py", self._content(30))
        self.edit(SESSION_A, "b.py", self._content(30, "y"))
        output = self.stop(SESSION_A, "REVIEW_CLEAN")

        self.assertEqual(len(self.review_calls), 2, "塊ごとに 1 回ずつ送る")
        self.assertIn("a.py", self.review_calls[0])
        self.assertIn("b.py", self.review_calls[1])
        for diff in self.review_calls:
            self.assertLessEqual(len(diff.encode()), self.entry.MAX_DIFF_BYTES)
        self.assertEqual(self.pending(SESSION_A), [])
        self.assertEqual(self.reviewed(SESSION_A), ["a.py", "b.py"])
        message = _parse_output(output)["systemMessage"]
        self.assertIn("2 ファイル, 2 回に分けて送信: cursor=完了 / cursor=完了", message)
        self.assertNotIn("繰り越し", message)

    def test_chunks_beyond_the_wait_limit_are_carried_with_an_estimate(self):
        """既定 timeout 300 秒・1 回 120 秒なら 3 回目 (240 秒時点) まで送り、4 回目は繰り越す。

        240 + 300 + 15 <= 600 / 360 + 300 + 15 > 600。
        """
        for rel, seed in (("a.py", "a"), ("b.py", "b"), ("c.py", "c"), ("d.py", "d")):
            self.edit(SESSION_A, rel, self._content(30, seed))
        output = self.stop_timed(SESSION_A, ["REVIEW_CLEAN"], seconds_per_review=120)

        self.assertEqual(len(self.review_calls), 3)
        self.assertEqual(self.pending(SESSION_A), [os.path.join(self.repo, "d.py")])
        self.assertEqual(self.reviewed(SESSION_A), ["a.py", "b.py", "c.py"])
        message = _parse_output(output)["systemMessage"]
        self.assertIn("1 ファイルは 1 回の応答終了あたりの待ち時間の上限 (10 分)", message)
        self.assertIn("あと約 1 回で送り終える見込み", message)
        self.assertIn("d.py", message)

        self.stop(SESSION_A, "REVIEW_CLEAN")
        self.assertReviewed("d.py")
        self.assertEqual(self.pending(SESSION_A), [])

    def test_long_timeout_sends_only_the_first_chunk(self):
        """timeout を上限 (600 秒) にすると 2 回目は起動しない (600 + 15 > 600)。"""
        os.environ["EXTERNAL_AI_POST_REVIEW_TIMEOUT"] = "600"
        self.edit(SESSION_A, "a.py", self._content(30))
        self.edit(SESSION_A, "b.py", self._content(30, "y"))
        self.stop_timed(SESSION_A, ["REVIEW_CLEAN"])

        self.assertReviewed("a.py")
        self.assertNotIn("b.py", self.review_calls[0])
        self.assertEqual(self.pending(SESSION_A), [os.path.join(self.repo, "b.py")])

        self.stop_timed(SESSION_A, ["REVIEW_CLEAN"])
        self.assertReviewed("b.py")
        self.assertNotIn("a.py", self.review_calls[0], "a.py は hash 記録済みで再掲されない")
        self.assertEqual(self.pending(SESSION_A), [])

    def test_deferred_file_is_not_starved_by_new_edits(self):
        """繰り越したファイルは次ターンの先頭に来る (新しい編集に追い越され続けない)。"""
        os.environ["EXTERNAL_AI_POST_REVIEW_TIMEOUT"] = "600"  # 1 Stop 1 塊にする
        self.edit(SESSION_A, "a.py", self._content(30))
        self.edit(SESSION_A, "z.py", self._content(30, "y"))
        self.stop_timed(SESSION_A, ["REVIEW_CLEAN"])
        self.assertReviewed("a.py")

        # 次ターンでアルファベット順で先に来る大きな編集を足しても z.py が先
        self.edit(SESSION_A, "b.py", self._content(30, "w"))
        self.stop_timed(SESSION_A, ["REVIEW_CLEAN"])
        self.assertReviewed("z.py")
        self.assertNotIn("b.py", self.review_calls[0])
        self.assertEqual(self.pending(SESSION_A), [os.path.join(self.repo, "b.py")])

        self.stop_timed(SESSION_A, ["REVIEW_CLEAN"])
        self.assertReviewed("b.py")
        self.assertEqual(self.pending(SESSION_A), [])

    def test_failed_chunk_goes_back_to_pending_and_others_are_recorded(self):
        self.edit(SESSION_A, "a.py", self._content(30))
        self.edit(SESSION_A, "b.py", self._content(30, "y"))
        output = self.stop_timed(SESSION_A, ["REVIEW_CLEAN", None])

        self.assertEqual(len(self.review_calls), 2)
        self.assertEqual(self.reviewed(SESSION_A), ["a.py"], "失敗した塊は hash を記録しない")
        self.assertEqual(self.pending(SESSION_A), [os.path.join(self.repo, "b.py")])
        message = _parse_output(output)["systemMessage"]
        self.assertIn("cursor=完了 / cursor=失敗", message)
        self.assertIn("1 ファイルは結果を取得できず (timeout / 失敗)。次ターンに持ち越し: b.py", message)
        self.assertIn("→ 指摘なし", message)

    def test_findings_cap_holds_back_later_chunks(self):
        """指摘の合計が上限を超えうる塊は送らずに繰り越す (Codex レビュー PR #128 の指摘)。

        1 回目・2 回目が 16000 字ずつ指摘を返すと、3 回目は 32000 + 16000 > 32000 で送らない。
        送ってから指摘を捨てると、返していない指摘の塊をレビュー済みにしてしまう。
        """
        for rel, seed in (("a.py", "a"), ("b.py", "b"), ("c.py", "c")):
            self.edit(SESSION_A, rel, self._content(30, seed))
        long_a = "- " + "a" * (self.entry.selection.MAX_OUTPUT_CHARS - 2)
        long_b = "- " + "b" * (self.entry.selection.MAX_OUTPUT_CHARS - 2)
        output = self.stop_timed(SESSION_A, [long_a, long_b, "REVIEW_CLEAN"])

        self.assertEqual(len(self.review_calls), 2)
        self.assertEqual(self.pending(SESSION_A), [os.path.join(self.repo, "c.py")])
        self.assertEqual(self.reviewed(SESSION_A), ["a.py", "b.py"])
        parsed = _parse_output(output)
        self.assertLessEqual(
            len(parsed["hookSpecificOutput"]["additionalContext"]),
            self.entry.MAX_FINDINGS_CHARS + 1000,
            "見出しと定型文を除いた指摘の合計が上限に収まる",
        )
        self.assertIn("この応答で返す指摘が多いため次の応答の終わりに繰り越し", parsed["systemMessage"])

    def test_clean_chunks_do_not_use_the_findings_cap(self):
        for rel, seed in (("a.py", "a"), ("b.py", "b"), ("c.py", "c")):
            self.edit(SESSION_A, rel, self._content(30, seed))
        long_a = "- " + "a" * (self.entry.selection.MAX_OUTPUT_CHARS - 2)
        self.stop_timed(SESSION_A, [long_a, "REVIEW_CLEAN", "REVIEW_CLEAN"])
        self.assertEqual(len(self.review_calls), 3)
        self.assertEqual(self.pending(SESSION_A), [])

    def test_findings_from_several_chunks_are_delivered_together(self):
        self.edit(SESSION_A, "a.py", self._content(30))
        self.edit(SESSION_A, "b.py", self._content(30, "y"))
        self.edit(SESSION_A, "c.py", self._content(30, "w"))
        output = self.stop_timed(SESSION_A, ["- 指摘 A", "REVIEW_CLEAN", "- 指摘 C"])

        parsed = _parse_output(output)
        context = parsed["hookSpecificOutput"]["additionalContext"]
        self.assertIn("### 1/2\n\n- 指摘 A", context)
        self.assertIn("### 2/2\n\n- 指摘 C", context)
        self.assertEqual(context.count("## 実装直後レビュー結果 (Cursor, 差分レビュー)"), 1)
        self.assertEqual(self.reviewed(SESSION_A), ["a.py", "b.py", "c.py"])
        self.assertIn("→ 指摘あり", parsed["systemMessage"])

    def test_single_50kb_file_is_truncated_and_marked_reviewed(self):
        self.edit(SESSION_A, "huge.py", self._content(50))
        output = self.stop(SESSION_A, "REVIEW_CLEAN")

        self.assertReviewed("huge.py")
        diff = self.review_calls[0]
        self.assertLessEqual(len(diff.encode()), self.entry.MAX_FILE_DIFF_BYTES)
        self.assertIn("(truncated for review", diff)
        message = _parse_output(output)["systemMessage"]
        self.assertIn("先頭のみ送信 (truncated)", message)
        self.assertIn("huge.py", message)
        self.assertEqual(self.pending(SESSION_A), [])

        # 切り詰め時は hash を記録する: 変わらなければ再掲しない
        self.stop(SESSION_A, "REVIEW_CLEAN")
        self.assertNotReviewed()

        # 末尾だけ変えても (hash は全文で取る) 再掲される
        self.edit(SESSION_A, "huge.py", self._content(50) + "tail\n")
        self.stop(SESSION_A, "REVIEW_CLEAN")
        self.assertReviewed("huge.py")

    def test_carry_over_keeps_claim_order_across_overflow_and_budget(self):
        """送れなかった塊 (rels の途中) が上限超過 (rels の外) より先に pending へ戻る。"""
        os.environ["EXTERNAL_AI_POST_REVIEW_TIMEOUT"] = "600"  # 1 Stop 1 塊にする
        self.entry.MAX_REVIEW_PATHS = 2
        self.edit(SESSION_A, "a.py", self._content(30))
        self.edit(SESSION_A, "b.py", self._content(30, "y"))
        self.edit(SESSION_A, "c.py", self._content(30, "w"))  # 上限超過で overflow
        self.stop_timed(SESSION_A, ["REVIEW_CLEAN"])
        self.assertReviewed("a.py")
        self.assertEqual(
            [os.path.basename(p) for p in self.pending(SESSION_A)], ["b.py", "c.py"]
        )

        self.stop_timed(SESSION_A, ["REVIEW_CLEAN"])
        self.assertReviewed("b.py")
        self.assertNotIn("c.py", self.review_calls[0])
        self.stop_timed(SESSION_A, ["REVIEW_CLEAN"])
        self.assertReviewed("c.py")
        self.assertEqual(self.pending(SESSION_A), [])

    def test_cursor_failure_keeps_deferred_and_submitted_pending(self):
        self.edit(SESSION_A, "a.py", self._content(30))
        self.edit(SESSION_A, "b.py", self._content(30, "y"))
        self.stop(SESSION_A, None)  # cursor 失敗
        self.assertEqual(
            [os.path.basename(p) for p in self.pending(SESSION_A)],
            ["a.py", "b.py"],
            "送ったものも繰り越したものも pending に残る (claim 順)",
        )
        state_path = os.path.join(
            self.tmpdir, "post-implementation-review", "state", f"{SESSION_A}.json"
        )
        with open(state_path) as f:
            self.assertEqual(json.load(f)["reviewed"], {}, "失敗時は hash を記録しない")

    def test_all_failed_stop_keeps_claim_order_with_overflow(self):
        """全部失敗した Stop は、送った a / b を上限超過の c より先に pending へ戻す。"""
        self.entry.MAX_REVIEW_PATHS = 2
        for rel in ("a.py", "b.py", "c.py"):
            self.edit(SESSION_A, rel, f"{rel} = 1\n")
        self.stop(SESSION_A, None)  # cursor 失敗
        self.assertEqual(
            [os.path.basename(p) for p in self.pending(SESSION_A)], ["a.py", "b.py", "c.py"]
        )

    def test_min_lines_skip_keeps_claim_order_with_overflow(self):
        """MIN_LINES で見送った Stop も、送るはずだった a / b を c より先に戻す。"""
        os.environ["EXTERNAL_AI_POST_REVIEW_MIN_LINES"] = "100"
        self.entry.MAX_REVIEW_PATHS = 2
        for rel in ("a.py", "b.py", "c.py"):
            self.edit(SESSION_A, rel, f"{rel} = 1\n")
        self.stop(SESSION_A, "REVIEW_CLEAN")
        self.assertEqual(self.review_calls, [])
        self.assertEqual(
            [os.path.basename(p) for p in self.pending(SESSION_A)], ["a.py", "b.py", "c.py"]
        )


class _Killed(BaseException):
    """hook のプロセスごと落ちたのと同じ (`except Exception` / `except OSError` を素通りする)。"""


class TestFailedStopSurvivesKill(HookTestCase):
    """全失敗・MIN_LINES 見送りの Stop が state の書き込みのどの直後に kill されても、claim した
    a / b / c は pending か in-flight に残る (in-flight に残れば、claim の主が居なくなった後の
    claim が回収する)。claim を外す書き込みと pending へ戻す書き込みが別だと、その間で落ちたときに
    繰り越し (c) が消える。
    """

    def _live(self, session_id: str) -> set[str]:
        path = os.path.join(
            self.tmpdir, "post-implementation-review", "state", f"{session_id}.json"
        )
        with open(path) as f:
            data = json.load(f)
        live = set(data["pending"])
        for entry in data["in_flight"].values():
            live.update(entry.get("paths") or [])
        return {os.path.basename(p) for p in live}

    def _stop_killed_after(self, session_id: str, writes: int | None, result: str | None) -> int:
        real = self.state.flock.rewrite
        count = [0]

        def rewrite(f, content):
            real(f, content)
            count[0] += 1
            if count[0] == writes:
                raise _Killed()

        with mock.patch.object(self.state.flock, "rewrite", side_effect=rewrite):
            try:
                self.stop(session_id, result)
            except _Killed:
                pass
        return count[0]

    def _assert_no_loss_at_any_kill_point(self, result: str | None) -> None:
        self.entry.MAX_REVIEW_PATHS = 2
        for rel in ("a.py", "b.py", "c.py"):
            self.edit("probe", rel, f"{rel} = 1\n")
        total = self._stop_killed_after("probe", None, result)
        for k in range(1, total + 1):
            session_id = f"{SESSION_A}-{k}"
            for rel in ("a.py", "b.py", "c.py"):
                self.edit(session_id, rel, f"{rel} = 1\n")
            self._stop_killed_after(session_id, k, result)
            with self.subTest(killed_after_write=k):
                self.assertEqual(self._live(session_id), {"a.py", "b.py", "c.py"})

    def test_all_failed_stop(self):
        self._assert_no_loss_at_any_kill_point(None)

    def test_min_lines_skip(self):
        os.environ["EXTERNAL_AI_POST_REVIEW_MIN_LINES"] = "100"
        self._assert_no_loss_at_any_kill_point("REVIEW_CLEAN")


class TestDisabledOrUnavailableSkipsGitAndState(HookTestCase):
    """無効化 / cursor 不在なら pre-tool・post-tool の先頭で
    即 return し、git status も state 書込も一切行わない。"""

    def _state_dir(self) -> str:
        return os.path.join(self.tmpdir, "post-implementation-review", "state")

    def _bashsnap_dir(self) -> str:
        return os.path.join(self.tmpdir, "post-implementation-review", "bashsnap")

    def test_disabled_pre_tool_writes_no_bash_snapshot(self):
        os.environ["EXTERNAL_AI_POST_REVIEW"] = "0"
        self.run_hook(
            "pre-tool",
            {
                "session_id": SESSION_A,
                "cwd": self.repo,
                "tool_name": "Bash",
                "tool_use_id": "tu_x",
                "tool_input": {"command": "echo hi"},
            },
        )
        self.assertFalse(os.path.exists(self._bashsnap_dir()))

    def test_disabled_post_tool_records_no_pending(self):
        os.environ["EXTERNAL_AI_POST_REVIEW"] = "0"
        self.edit(SESSION_A, "a.txt", "v1\n")
        self.assertFalse(os.path.exists(self._state_dir()))

    def test_cursor_unavailable_skips_pre_and_post_tool(self):
        with mock.patch.object(self.cursor, "is_available", return_value=False):
            self.run_hook(
                "pre-tool",
                {
                    "session_id": SESSION_A,
                    "cwd": self.repo,
                    "tool_name": "Bash",
                    "tool_use_id": "tu_x",
                    "tool_input": {"command": "echo hi"},
                },
            )
            self.edit(SESSION_A, "a.txt", "v1\n")
        self.assertFalse(os.path.exists(self._state_dir()))
        self.assertFalse(os.path.exists(self._bashsnap_dir()))

    def test_enabled_and_available_still_writes_state(self):
        """回帰: 有効時は従来どおり state を書く (早期 return が常時 skip になっていない)。"""
        self.edit(SESSION_A, "a.txt", "v1\n")
        self.assertIn(os.path.join(self.repo, "a.txt"), self.pending(SESSION_A))


class TestNoOpStopCreatesNoStateFile(HookTestCase):
    """編集 0 件のターンの Stop で state ファイルが新規生成
    されない (claim_pending が state ファイル皆無のセッションを開かない)。"""

    def test_no_op_stop_creates_no_state_file(self):
        state_path = os.path.join(
            self.tmpdir, "post-implementation-review", "state", f"{SESSION_A}.json"
        )
        self.stop(SESSION_A, "REVIEW_CLEAN")
        self.assertNotReviewed()
        self.assertFalse(os.path.exists(state_path))

    def test_state_file_is_created_once_something_is_pending(self):
        """回帰: 実際に何かが起きたセッションでは今までどおり state を書く。"""
        state_path = os.path.join(
            self.tmpdir, "post-implementation-review", "state", f"{SESSION_A}.json"
        )
        self.edit(SESSION_A, "a.txt", "v1\n")
        self.assertTrue(os.path.exists(state_path))


FINDINGS = "1. **直接影響** — 何か壊れる"


class TestRecursionGuard(HookTestCase):
    """`stop_hook_active` で skip するのは「この hook が継続させた直後」と block mode だけ。

    `/goal` は session スコープの Stop hook で、その継続中の Stop は全部
    `stop_hook_active=True` で届く (CLI 2.1.306 で実測)。0.14.0 までは true で一律に
    skip していたため、`/goal` の 2 ターン目以降がゴールの終わりまでレビューされなかった。
    """

    def _assert_skipped_and_kept(self, rel: str) -> None:
        self.assertNotReviewed()
        self.assertIn(
            os.path.join(self.repo, rel),
            self.pending(SESSION_A),
            "再帰防止でスキップしても pending は温存されること",
        )

    def test_goal_continuation_is_reviewed(self):
        """他の Stop hook (`/goal`) が継続させた Stop はレビューする (既定の context mode)。"""
        self.edit(SESSION_A, "a.txt", "v1\n")
        self.stop(SESSION_A, "REVIEW_CLEAN", stop_hook_active=True)
        self.assertReviewed("a.txt")

    def test_goal_continuation_is_reviewed_after_a_clean_review(self):
        """指摘なし (systemMessage だけ) はターンを継続させないので、次の継続は他者のもの。"""
        self.edit(SESSION_A, "a.txt", "v1\n")
        self.stop(SESSION_A, "REVIEW_CLEAN")
        self.assertReviewed("a.txt")
        self.edit(SESSION_A, "a.txt", "v2\n")
        self.stop(SESSION_A, "REVIEW_CLEAN", stop_hook_active=True)
        self.assertReviewed("a.txt")

    def test_stop_right_after_own_findings_is_skipped(self):
        """この hook が additionalContext で継続させた直後の Stop は skip する。"""
        self.edit(SESSION_A, "a.txt", "v1\n")
        data = json.loads(self.stop(SESSION_A, FINDINGS))
        self.assertIn("additionalContext", data["hookSpecificOutput"])
        self.edit(SESSION_A, "a.txt", "v2\n")
        self.stop(SESSION_A, "REVIEW_CLEAN", stop_hook_active=True)
        self._assert_skipped_and_kept("a.txt")

    def test_skip_lasts_for_one_stop_only(self):
        """skip した次の継続 (`/goal` による) はレビューする — 印は 1 回で消える。"""
        self.edit(SESSION_A, "a.txt", "v1\n")
        self.stop(SESSION_A, FINDINGS)
        self.edit(SESSION_A, "a.txt", "v2\n")
        self.stop(SESSION_A, "REVIEW_CLEAN", stop_hook_active=True)
        self.assertNotReviewed()
        self.stop(SESSION_A, "REVIEW_CLEAN", stop_hook_active=True)
        self.assertReviewed("a.txt")

    def test_mark_is_cleared_by_a_fresh_stop(self):
        """継続後の Stop が (中断などで) 来ず、次が新しいターンの Stop だった場合も印は消える。"""
        self.edit(SESSION_A, "a.txt", "v1\n")
        self.stop(SESSION_A, FINDINGS)
        self.edit(SESSION_A, "a.txt", "v2\n")
        self.stop(SESSION_A, "REVIEW_CLEAN")
        self.assertReviewed("a.txt")
        self.edit(SESSION_A, "a.txt", "v3\n")
        self.stop(SESSION_A, "REVIEW_CLEAN", stop_hook_active=True)
        self.assertReviewed("a.txt")

    def test_findings_on_a_continued_stop_mark_the_next_one(self):
        """`/goal` の継続中に出した指摘の直後も skip する (印は継続中の Stop でも立つ)。"""
        self.edit(SESSION_A, "a.txt", "v1\n")
        self.stop(SESSION_A, FINDINGS, stop_hook_active=True)
        self.assertReviewed("a.txt")
        self.edit(SESSION_A, "a.txt", "v2\n")
        self.stop(SESSION_A, "REVIEW_CLEAN", stop_hook_active=True)
        self._assert_skipped_and_kept("a.txt")

    def test_block_mode_skips_every_continued_stop(self):
        """block mode は 0.14.0 までと同じく `stop_hook_active` で一律に skip する。"""
        os.environ["EXTERNAL_AI_POST_REVIEW_MODE"] = "block"
        self.edit(SESSION_A, "a.txt", "v1\n")
        self.stop(SESSION_A, "REVIEW_CLEAN", stop_hook_active=True)
        self._assert_skipped_and_kept("a.txt")

    def test_disabled_feature_never_resolves_mode_on_continued_stop(self):
        """機能 off の利用者には、継続中の Stop で mode 解決 (= 版数検出の subprocess) を走らせない。"""
        os.environ["EXTERNAL_AI_POST_REVIEW"] = "0"
        self.edit(SESSION_A, "a.txt", "v1\n")
        with mock.patch.object(
            self.entry, "get_mode", side_effect=AssertionError("get_mode が呼ばれた")
        ), mock.patch.object(
            self.entry, "_claude_code_version", side_effect=AssertionError("版数検出が走った")
        ):
            self.stop(SESSION_A, "REVIEW_CLEAN", stop_hook_active=True)
        self.assertNotReviewed()

    def test_block_decision_also_marks_the_next_stop(self):
        """`decision: "block"` もターンを継続させる。mode を戻した直後の Stop でも skip する。"""
        os.environ["EXTERNAL_AI_POST_REVIEW_MODE"] = "block"
        self.edit(SESSION_A, "a.txt", "v1\n")
        self.assertEqual(json.loads(self.stop(SESSION_A, FINDINGS))["decision"], "block")
        os.environ["EXTERNAL_AI_POST_REVIEW_MODE"] = "context"
        self.edit(SESSION_A, "a.txt", "v2\n")
        self.stop(SESSION_A, "REVIEW_CLEAN", stop_hook_active=True)
        self._assert_skipped_and_kept("a.txt")

    def test_unreadable_mark_keeps_the_guard(self):
        """印が読めない (OSError) ときは再帰防止を外さない側に倒す。"""
        self.edit(SESSION_A, "a.txt", "v1\n")
        with mock.patch.object(self.state, "_locked_state", side_effect=OSError("boom")):
            try:
                marked = self.state.take_continued_turn(SESSION_A)
            except OSError as exc:
                self.fail(f"OSError が漏れた: {exc}")
        self.assertTrue(marked)

    def test_unwritable_mark_does_not_raise(self):
        """印を書けない (OSError) ときも hook を落とさない。"""
        with mock.patch.object(self.state, "_locked_state", side_effect=OSError("boom")):
            try:
                self.state.record_continued_turn(SESSION_A)
            except OSError as exc:
                self.fail(f"OSError が漏れた: {exc}")

    def test_no_state_file_means_no_mark(self):
        """state ファイルが無いセッションでは印なし、かつファイルを作らない。"""
        path = os.path.join(
            self.tmpdir, "post-implementation-review", "state", f"{SESSION_B}.json"
        )
        self.assertFalse(self.state.take_continued_turn(SESSION_B))
        self.assertFalse(os.path.exists(path))


class TestGuards(HookTestCase):
    """無効化スイッチ。"""

    def test_disable_switch(self):
        os.environ["EXTERNAL_AI_POST_REVIEW"] = "0"
        self.edit(SESSION_A, "a.txt", "v1\n")
        self.stop(SESSION_A, "REVIEW_CLEAN")
        self.assertNotReviewed()

    def test_legacy_max_zero_still_disables(self):
        """v0.2.0 で `MAX=0` を無効化スイッチとして使っていた環境の互換。"""
        del os.environ["EXTERNAL_AI_POST_REVIEW"]
        os.environ["EXTERNAL_AI_POST_REVIEW_MAX"] = "0"
        self.edit(SESSION_A, "a.txt", "v1\n")
        self.stop(SESSION_A, "REVIEW_CLEAN")
        self.assertNotReviewed()

    def test_legacy_max_two_no_longer_caps_reviews(self):
        """回数予算は撤廃済み — 3 ターン目以降も黙って止まらない。"""
        del os.environ["EXTERNAL_AI_POST_REVIEW"]
        os.environ["EXTERNAL_AI_POST_REVIEW_MAX"] = "2"
        for i in range(4):
            self.edit(SESSION_A, "a.txt", f"v{i}\n")
            self.stop(SESSION_A, "REVIEW_CLEAN")
            self.assertReviewed("a.txt")


class TestReviewCopyPermissions(HookTestCase):
    """内部バックログ: レビュー結果の参照コピー (コード抜粋を含む) が共有 $TMPDIR で
    他ユーザーから読めないこと。"""

    def test_review_copy_file_is_created_with_0600(self):
        self.edit(SESSION_A, "a.txt", "v1\n")
        output = self.stop(SESSION_A, "1. **直接影響** — 何か壊れる")
        self.assertBlocked(output)
        path = self.state.review_copy_path(SESSION_A)
        self.assertEqual(os.stat(path).st_mode & 0o777, 0o600)


class TestUnsafeStateDir(HookTestCase):
    """共有 $TMPDIR で他ユーザーが先回りして状態ディレクトリを
    作った場合、使わずにレビューを拒否する (`_common/flock.py` の
    `ensure_private_root`)。"""

    def _state_root(self) -> str:
        return os.path.join(self.tmpdir, "post-implementation-review")

    def test_world_writable_state_root_is_refused(self):
        """regression: 状態ディレクトリが (pending 記録後 Stop までの間に) 誰でも
        書けるディレクトリへ変わっていても、黙って受け入れずレビューを拒否し、
        その旨を 1 行通知する。

        `self.edit()` を**先に**呼んで通常どおり pending へ記録させてから
        ディレクトリを緩める順序にしている: `handle_post_tool` も
        `ensure_private_root` を呼ぶため (`_private_root_ok`)、先に緩めてから
        `self.edit()` を呼ぶと PostToolUse の時点で締め直され (自分所有なので
        chmod は成功する)、Stop 側の検査を確かめる前に安全な状態へ戻ってしまう。
        `os.mkdir(mode=...)` は umask でマスクされうるため、`os.chmod` で
        明示的に 0o777 にする (verifying-changes-empirically の負テスト作法)。
        """
        self.edit(SESSION_A, "a.py", "print(1)\n")
        abs_path = os.path.join(self.repo, "a.py")
        self.assertIn(abs_path, self.pending(SESSION_A))

        root = self._state_root()
        os.chmod(root, 0o777)
        self.assertEqual(
            os.stat(root).st_mode & 0o777, 0o777, "umask でマスクされていないこと"
        )

        output = self.stop(SESSION_A, "REVIEW_CLEAN")

        self.assertNotReviewed()
        message = json.loads(output)["systemMessage"] if output else ""
        self.assertIn("状態ディレクトリ", message)
        self.assertEqual(
            self.pending(SESSION_A),
            [abs_path],
            "claim せずに抜けるので pending は消費されず残ること",
        )

    def test_post_tool_does_not_write_into_unsafe_root(self):
        """PostToolUse 単体でも安全でなければ state を書き込まない。Stop 側だけ
        ガードすると、その前の PostToolUse (edit) が既に攻撃者のディレクトリへ
        書き込んでしまう。"""
        root = self._state_root()
        os.makedirs(root)
        os.chmod(root, 0o777)

        self.edit(SESSION_A, "a.py", "print(1)\n")

        self.assertFalse(
            os.path.exists(os.path.join(root, "state")),
            "安全でないディレクトリの配下に state/ を作ってしまった",
        )

    def test_dir_owned_by_other_user_is_refused(self):
        """所有者違いは締め直しようがないため、恒久的に拒否し続ける。"""
        root = self._state_root()
        os.makedirs(root, exist_ok=True)
        os.chmod(root, 0o700)

        with mock.patch("os.geteuid", return_value=os.geteuid() + 12345):
            self.edit(SESSION_A, "a.py", "print(1)\n")
            output = self.stop(SESSION_A, "REVIEW_CLEAN")

        self.assertNotReviewed()
        message = json.loads(output)["systemMessage"] if output else ""
        self.assertIn("状態ディレクトリ", message)

    def test_safe_root_is_unaffected(self):
        """回帰: 通常時 (新規作成 / 既に 0o700・自分所有) は従来どおりレビューが走る。"""
        self.edit(SESSION_A, "a.py", "print(1)\n")
        self.stop(SESSION_A, "REVIEW_CLEAN")
        self.assertReviewed("a.py")

    def test_disabled_switch_suppresses_notice_even_with_hostile_dir(self):
        """regression (マージ前レビューの指摘): 機能を無効化している利用者には、状態
        ディレクトリが安全でなくても通知を出さない。`ensure_private_root` の
        検査を `review_enabled()` / `cursor.is_available()` より**前**に置くと、
        この機能を使っていない利用者にまで毎ターン無関係な通知が出てしまう。"""
        root = self._state_root()
        os.makedirs(root)
        os.chmod(root, 0o777)

        os.environ["EXTERNAL_AI_POST_REVIEW"] = "0"
        output = self.stop(SESSION_A, "REVIEW_CLEAN")

        self.assertNotReviewed()
        self.assertEqual(output, "", "無効化中は無出力のはず (通知も出さない)")

    def test_cursor_unavailable_suppresses_notice_even_with_hostile_dir(self):
        """regression (マージ前レビューの指摘): cursor 未インストール環境も同様に無出力。"""
        root = self._state_root()
        os.makedirs(root)
        os.chmod(root, 0o777)

        with mock.patch.object(self.cursor, "is_available", return_value=False):
            output = self.stop(SESSION_A, "REVIEW_CLEAN")

        self.assertNotReviewed()
        self.assertEqual(output, "", "cursor 未インストール中は無出力のはず (通知も出さない)")


class TestCursorLaunchCwd(HookTestCase):
    """cursor はリポジトリ root (payload の cwd ではなく worktree_root) で起動すること。

    差分のパス (gitscan が返す worktree root 相対) と cursor のワークスペースが
    食い違うと、サブディレクトリで Claude Code を起動したセッションで cursor 側の
    参照・探索が外れる (内部バックログ)。
    """

    def test_review_is_invoked_with_worktree_root_as_cwd(self):
        self.edit(SESSION_A, "a.py", "v1\n")
        self.stop(SESSION_A, "REVIEW_CLEAN")
        self.assertReviewed("a.py")
        self.assertEqual(self.review_cwds, [self.repo])


class TestSameTurnCommitNotification(HookTestCase):
    """HEAD 基準の diff が空になったパス (同一ターン内 commit 等) は、復元を
    試みず `systemMessage` で「取得できなかった」と通知する (黙って消費しない)。

    以前 (0.9.0 導入時) は、前回 Stop が記録した HEAD を基点に
    `git rev-list --not --remotes` で「手元由来」(どのリモートにも存在しない)
    と証明できれば、基点まで遡った diff を復元して送る経路があった。この証明は
    「リモート由来でない」ことしか示しておらず「このセッションが書いた」ことは
    示していない。同一 worktree を共有する別のローカルの書き手 (別セッション・
    人間の手動 commit) が push せずに同じパスへ commit すると、その内容が
    丸ごと外部へ送信されてしまうことがマージ前レビューで実演された
    (`test_other_local_writer_commit_is_not_leaked` が回帰テスト)。pull/merge
    経由の混入は元から遮断できていたが、これは別ベクトルだった (pull/merge で
    入った commit も Stop 経路では同一ターン内 commit と同じ「取得できなかった」通知に
    なる。専用の分岐は無く、`test_same_turn_commit_is_reported_not_reviewed` が
    その経路を固定する)。

    安全な復元には編集時点の内容退避が要り、「PostToolUse を軽く保つ」という
    既存の設計と衝突するため、復元機構そのものを撤去し、常に「取得できない」と
    報告するだけにする (送信範囲が広がる方向には倒さない)。

    `test_noop_edit_does_not_send_an_unrelated_historical_diff` は**復元を再実装する
    ときの床**。「HEAD 基準 diff が空」の最も多い原因は同一ターン内 commit ではなく
    **内容を変えなかった編集**で、そのとき「そのパスを最後に変更した commit」は
    このターンの成果ではない。内容指紋 (編集直後のディスク内容の sha256) の一致だけを
    根拠にすると、この場合も一致してしまう (編集前後で内容が変わっていないため) ので、
    無関係な履歴の差分を外部 AI CLI へ送ることになる。
    """

    def _establish_history(self) -> None:
        """レビュー履歴が既にあるセッションでも結果が変わらないことを示すための
        前段 (何かを 1 回レビューさせておくだけ)。"""
        self.edit(SESSION_A, "warmup.txt", "hello\n")
        self.stop(SESSION_A, "REVIEW_CLEAN")
        self.assertReviewed("warmup.txt")

    def test_same_turn_commit_is_reported_not_reviewed(self):
        """同一ターン内で commit した変更は、レビューされる代わりに
        「取得できませんでした」と報告される (復元しない)。"""
        self._establish_history()

        self.edit(SESSION_A, "a.py", "print(1)\n")
        _testutil.git(self.repo, "add", "a.py")
        _testutil.git(self.repo, "commit", "-qm", "self commit")

        output = self.stop(SESSION_A, "REVIEW_CLEAN")
        self.assertNotReviewed()
        message = json.loads(output)["systemMessage"] if output else ""
        self.assertIn("取得できませんでした", message)
        self.assertIn("a.py", message)
        self.assertNotIn("print(1)", message, "通知には内容を出さない")
        self.assertEqual(
            self.pending(SESSION_A), [], "取得できなかったパスが pending に残り続けないこと"
        )

    def test_noop_edit_does_not_send_an_unrelated_historical_diff(self):
        """floor: **内容を変えなかった編集**でも HEAD 基準 diff は空になる。このとき
        「そのパスを最後に変更した commit」の差分を復元して送ってはいけない。

        編集ツールが既存と同じ内容を書いた場合 (同じ内容の Write、revert して戻した
        編集など) も pending には積まれるが、そのパスの最後の commit はこのターンの
        成果ではなく、**このセッションが一度も見ていない内容** (その commit が消した
        行) を含みうる。復元を再実装するときは「内容がこのセッションのものか」だけ
        でなく「その commit をこのターンに作ったか」まで示す必要がある。
        """
        _testutil.write(self.repo, "a.py", "keep = 1\n")
        _testutil.git(self.repo, "add", "a.py")
        _testutil.git(self.repo, "commit", "-qm", "history before the session")
        _testutil.write(self.repo, "a.py", "keep = 1\nNOT_OUR_CHANGE = 2\n")
        _testutil.git(self.repo, "add", "a.py")
        _testutil.git(self.repo, "commit", "-qm", "a change this session did not make")

        # 内容は 1 バイトも変わらない編集 (ディスク上の内容は HEAD と同一のまま)
        self.edit(SESSION_A, "a.py", "keep = 1\nNOT_OUR_CHANGE = 2\n")

        output = self.stop(SESSION_A, "REVIEW_CLEAN")
        self.assertNotReviewed()
        message = json.loads(output)["systemMessage"] if output else ""
        self.assertIn("取得できませんでした", message)
        self.assertNotIn("NOT_OUR_CHANGE", message)
        self.assertEqual(self.pending(SESSION_A), [])

    def test_other_local_writer_commit_is_not_leaked(self):
        """regression: マージ前レビューで実演された脆弱性。別のローカルの書き手
        (このセッションの hook を経由しない、別セッション・人間の手動 commit を
        模す) が push せずに同じパスへ commit した内容を、外部 AI CLI へ送らない
        こと。

        `_establish_history()` で先にレビューを 1 回走らせておくのは、旧
        (基点フォールバック) コードが `base_sha` を確立していない最初の Stop
        では復元を試みる余地が無く、この回帰の再現にならないため。
        """
        self._establish_history()

        self.edit(SESSION_A, "a.py", "print('session A')\n")
        # このセッションの hook を経由しない、別の書き手による直接 commit。
        # push していないので、旧コードの `is_local_only_range` では
        # 「手元由来」と判定され、基点まで遡った diff の復元経路に入って
        # `diff_since` がこの内容を拾って送ってしまっていた。
        _testutil.write(self.repo, "a.py", "print('someone else entirely')\n")
        _testutil.git(self.repo, "add", "a.py")
        _testutil.git(self.repo, "commit", "-qm", "another local writer's commit")

        output = self.stop(SESSION_A, "REVIEW_CLEAN")
        self.assertNotReviewed()
        message = json.loads(output)["systemMessage"] if output else ""
        self.assertIn("取得できませんでした", message)
        self.assertNotIn("someone else entirely", message)
        self.assertEqual(self.pending(SESSION_A), [])

    def test_first_ever_stop_with_committed_change_is_reported(self):
        """セッション初回の Stop でも、commit 済みで空になったパスを
        黙って消費しない。"""
        self.edit(SESSION_A, "a.py", "print(1)\n")
        _testutil.git(self.repo, "add", "a.py")
        _testutil.git(self.repo, "commit", "-qm", "self commit")

        output = self.stop(SESSION_A, "REVIEW_CLEAN")
        self.assertNotReviewed()
        message = json.loads(output)["systemMessage"] if output else ""
        self.assertIn("a.py", message)
        self.assertEqual(self.pending(SESSION_A), [])

    def test_edit_without_commit_is_unaffected(self):
        """回帰: commit を挟まない通常編集は影響を受けず、従来どおりレビューされる。"""
        self.edit(SESSION_A, "a.py", "print(1)\n")  # commit しない
        output = self.stop(SESSION_A, "REVIEW_CLEAN")
        self.assertReviewed("a.py", "print(1)")
        message = json.loads(output)["systemMessage"] if output else ""
        self.assertNotIn("取得できませんでした", message)

    def test_committed_deletion_is_reported_not_silently_dropped(self):
        """regression (マージ前レビューの指摘): 追跡ファイルの削除が同一ターン内で commit
        されると、HEAD 基準の diff だけでなくディスク上のパスも消える。旧コードは
        `os.path.exists` も条件にしていたため、この場合だけ通知対象から漏れて
        黙って消費されていた (通知もレビューもされないまま claim が完了する)。

        `a.py` を先に tracked にしておくのは、削除が「意味のある変更」になる
        ため (untracked のまま消しても HEAD 基準 diff は最初から空)。削除は
        `os.remove` + `self.bash()` (Bash 相当: pre/post の git status 差分で検出)
        で pending に積み、その後 `git add -A` + `git commit` を直接呼んで
        **同一ターン内** (次の Stop より前) に削除を commit する (Bash を経由した
        commit そのものはテストの都合上 hook を経由せず直接 git を叩く —
        test_same_turn_commit_is_reported_not_reviewed と同じ簡略化)。
        """
        _testutil.write(self.repo, "a.py", "print(1)\n")
        _testutil.git(self.repo, "add", "a.py")
        _testutil.git(self.repo, "commit", "-qm", "add a.py")

        def mutate():
            os.remove(os.path.join(self.repo, "a.py"))

        self.bash(SESSION_A, "tu_del_a", mutate)
        self.assertIn(os.path.join(self.repo, "a.py"), self.pending(SESSION_A))

        # 同一ターン内で削除を commit する (docstring 参照)。
        _testutil.git(self.repo, "add", "-A")
        _testutil.git(self.repo, "commit", "-qm", "remove a.py")

        output = self.stop(SESSION_A, "REVIEW_CLEAN")
        self.assertNotReviewed()
        message = json.loads(output)["systemMessage"] if output else ""
        self.assertIn("取得できませんでした", message)
        self.assertIn("a.py", message)
        self.assertEqual(
            self.pending(SESSION_A), [], "取得できなかったパスが pending に残り続けないこと"
        )


if __name__ == "__main__":
    unittest.main()
