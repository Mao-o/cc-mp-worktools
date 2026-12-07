"""同梱スクリプトのテスト。gh は偽物 (呼び出しを記録するだけ) に差し替えて動かす。"""
from __future__ import annotations

import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

_SCRIPTS = Path(__file__).resolve().parent.parent
_BASH = shutil.which("bash")

_FAKE_GH = """#!{python}
import json, os, sys
with open(os.environ["FAKE_GH_LOG"], "a", encoding="utf-8") as f:
    f.write(json.dumps(sys.argv[1:], ensure_ascii=False) + "\\n")
if sys.argv[1:3] == ["pr", "view"] and os.environ.get("FAKE_HEAD"):
    print(os.environ["FAKE_HEAD"])
"""


@unittest.skipIf(_BASH is None or os.name == "nt", "bash が必要")
class ScriptTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        bin_dir = self.tmp / "bin"
        bin_dir.mkdir()
        gh = bin_dir / "gh"
        gh.write_text(_FAKE_GH.format(python=sys.executable), encoding="utf-8")
        gh.chmod(gh.stat().st_mode | stat.S_IXUSR)
        self.log = self.tmp / "gh.log"
        self.env = {**os.environ, "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}", "FAKE_GH_LOG": str(self.log)}

    def tearDown(self):
        self._tmp.cleanup()

    def run_script(self, name, *args, cwd=None):
        return subprocess.run(
            [_BASH, str(_SCRIPTS / name), *args],
            cwd=cwd, env=self.env, capture_output=True, text=True, encoding="utf-8", timeout=60,
        )

    def calls(self):
        import json

        if not self.log.exists():
            return []
        return [json.loads(line) for line in self.log.read_text(encoding="utf-8").splitlines()]

    def test_all_scripts_parse(self):
        for script in sorted(_SCRIPTS.glob("*.sh")):
            with self.subTest(script=script.name):
                r = subprocess.run([_BASH, "-n", str(script)], capture_output=True, text=True)
                self.assertEqual(r.returncode, 0, r.stderr)

    def comments(self):
        return [c for c in self.calls() if c[:2] == ["pr", "comment"]]

    def test_trigger_posts_summary_then_bare_mention(self):
        # サマリには依頼時の head を HTML コメントで書き添え、@codex review は単独で送る
        self.env["FAKE_HEAD"] = "abc123def456"
        r = self.run_script("pr-codex-trigger.sh", "12", "R1 の 2 件に対応しました")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(
            self.comments(),
            [
                ["pr", "comment", "12", "--body", "R1 の 2 件に対応しました\n\n<!-- codex-review-head: abc123def456 -->"],
                ["pr", "comment", "12", "--body", "@codex review"],
            ],
        )

    def test_trigger_with_summary_file_and_without_summary(self):
        summary = self.tmp / "summary.md"
        summary.write_text("- fixed\n", encoding="utf-8")
        self.env["FAKE_HEAD"] = "abc123def456"
        self.run_script("pr-codex-trigger.sh", "3", str(summary))
        self.run_script("pr-codex-trigger.sh", "3")
        self.assertEqual(
            self.comments(),
            [
                ["pr", "comment", "3", "--body", "- fixed\n\n<!-- codex-review-head: abc123def456 -->"],
                ["pr", "comment", "3", "--body", "@codex review"],
                ["pr", "comment", "3", "--body", "レビュー対象の head: `abc123def456`\n<!-- codex-review-head: abc123def456 -->"],
                ["pr", "comment", "3", "--body", "@codex review"],
            ],
        )

    def test_trigger_without_head_posts_only_what_was_given(self):
        # head が取れないとき (gh の失敗など) は書き添えを省く
        self.run_script("pr-codex-trigger.sh", "4", "summary")
        self.run_script("pr-codex-trigger.sh", "4")
        self.assertEqual(
            self.comments(),
            [
                ["pr", "comment", "4", "--body", "summary"],
                ["pr", "comment", "4", "--body", "@codex review"],
                ["pr", "comment", "4", "--body", "@codex review"],
            ],
        )

    def test_trigger_requires_pr_number(self):
        self.assertNotEqual(self.run_script("pr-codex-trigger.sh").returncode, 0)
        self.assertEqual(self.calls(), [])

    def test_trigger_missing_summary_file_posts_nothing(self):
        # パスに見える引数 (空白も改行も含まない 1 語) でファイルが無いときは、gh を呼ばずに exit 2 で
        # 止まる (パスの文字列を PR に投稿しない)。各ケースは「パスに見える」条件のうち 1 つだけに当たる
        # 形にしてある。一時 dir のパスに空白が入っても結果が変わらないよう、絶対パスは一時 dir に頼らない
        self.env["FAKE_HEAD"] = "abc123def456"
        (self.tmp / "dir.md").mkdir()
        cases = {
            "/ で始まる": "/nonexistent-codex-pr-review-test/r3_summary",
            "ディレクトリ": "dir.md",
            "~ で始まる": "~/r3_summary",
            "./ で始まる": "./r3_summary",
            "../ で始まる": "../r3/summary",
            ".md で終わる": "r3_summary.md",
            ".MD で終わる": "R3.MD",
            ".txt で終わる": "out/r3.txt",
            ".TXT で終わる": "R3.TXT",
            ".markdown で終わる": "r3.markdown",
        }
        for label, arg in cases.items():
            with self.subTest(label):
                self.log.unlink(missing_ok=True)
                r = self.run_script("pr-codex-trigger.sh", "9", arg, cwd=self.tmp)
                self.assertEqual(r.returncode, 2, r.stderr)
                self.assertEqual(self.calls(), [])
                self.assertIn(arg, r.stderr)

    def test_trigger_text_that_does_not_look_like_a_path_is_posted(self):
        # パスに見えない本文は従来どおりそのまま投稿する。空白か改行を含めば、/ などで始まっても本文
        self.env["FAKE_HEAD"] = "abc123def456"
        cases = {
            "/ を含むが空白なし・拡張子なし": "R1/R2対応",
            "空白を含み .md で終わる": "see notes.md",
            "複数行で / で始まる": "/simplify の結果\n- 2 件直した",
            "版番号": "v0.1.2",
            "/ で始まり空白を含む": "/simplify の指摘 2 件に対応",
            "~ で始まり空白を含む": "~10% 速くした",
            "./ で始まり空白を含む": "./scripts の判定を直した",
            "../ で始まり空白を含む": "../ の参照を直した",
            "空白を含む無いパス (本文と区別できない)": "/nonexistent dir/r3_summary.md",
            "改行だけを含み / で始まる": "/R1対応\n/R2対応",
            "タブだけを含み / で始まる": "/R1\t対応",
        }
        for label, arg in cases.items():
            with self.subTest(label):
                self.log.unlink(missing_ok=True)
                r = self.run_script("pr-codex-trigger.sh", "9", arg, cwd=self.tmp)
                self.assertEqual(r.returncode, 0, r.stderr)
                self.assertEqual(
                    self.comments(),
                    [
                        ["pr", "comment", "9", "--body", f"{arg}\n\n<!-- codex-review-head: abc123def456 -->"],
                        ["pr", "comment", "9", "--body", "@codex review"],
                    ],
                )

    def test_commit_safe_uses_message_file(self):
        repo = self.tmp / "repo"
        repo.mkdir()
        for args in (["init", "-q", "-b", "main"], ["config", "user.name", "T"], ["config", "user.email", "t@e"],
                     ["config", "commit.gpgsign", "false"]):
            subprocess.run(["git", *args], cwd=repo, check=True)
        (repo / "a.txt").write_text("a\n", encoding="utf-8")
        subprocess.run(["git", "add", "a.txt"], cwd=repo, check=True)
        msg = self.tmp / "msg.txt"
        msg.write_text("feat: 日本語の件名\n\n本文\n", encoding="utf-8")
        r = self.run_script("pr-commit-safe.sh", str(msg), cwd=repo)
        self.assertEqual(r.returncode, 0, r.stderr)
        subject = subprocess.run(["git", "log", "-1", "--format=%s"], cwd=repo, capture_output=True, text=True, encoding="utf-8").stdout
        self.assertEqual(subject.strip(), "feat: 日本語の件名")
        self.assertFalse(msg.exists())  # --keep なしでは消す



# status 用の偽 gh: URL ごとに用意した JSON を返し、--jq は本物の jq で評価する
_STATUS_GH = """#!{python}
import json, os, subprocess, sys
args = sys.argv[1:]
if args[:2] == ["repo", "view"]:
    print("o/r"); sys.exit(0)
if args[:1] != ["api"]:
    sys.exit(0)
url = next(a for a in args[1:] if a.startswith("repos/")).split("?")[0]
data = json.load(open(os.environ["FAKE_GH_DATA"], encoding="utf-8")).get(url, [])
if data == "__gh_error__":  # この URL だけ gh が失敗する
    sys.stderr.write("gh: HTTP 502\\n"); sys.exit(1)
if "--jq" in args:
    expr = args[args.index("--jq") + 1]
    r = subprocess.run(["jq", "-r", expr], input=json.dumps(data), capture_output=True, text=True)
    sys.stdout.write(r.stdout)
    sys.stderr.write(r.stderr)
    sys.exit(r.returncode)  # 本物の gh は --jq が失敗すると 0 以外で終わる (未確認の仮定)
else:
    print(json.dumps(data))
"""

_BOT = {"login": "chatgpt-codex-connector[bot]"}
_CI = {"login": "ci-helper[bot]"}
_ME = {"login": "me"}


def _react(content: str, at: str, user: dict = _BOT) -> dict:
    return {"content": content, "created_at": at, "user": user}


def _review(commit: str, at: str, rid: int = 9) -> dict:
    return {"id": rid, "submitted_at": at, "state": "COMMENTED", "commit_id": commit, "user": _BOT}


# two_triggers の 2 つのサイクル: aaa1111 の依頼 (trigger 2, 00:00) と bbb2222 の依頼 (trigger 4, 00:03)
_PREV_EYES = _react("eyes", "2026-01-02T00:00:10Z")
_PREV_UP_LATE = _react("+1", "2026-01-02T00:05:00Z")  # 前の依頼への 👍 が、最新の trigger より後に届いた
_LAST_EYES = _react("eyes", "2026-01-02T00:03:10Z")
_LAST_UP = _react("+1", "2026-01-02T00:08:00Z")


@unittest.skipIf(_BASH is None or os.name == "nt" or shutil.which("jq") is None, "bash と jq が必要")
class StatusVerdictTest(unittest.TestCase):
    """最新の @codex review 以降の Codex の応答だけで verdict を出す。"""

    def run_status(self, data: dict) -> subprocess.CompletedProcess:
        with tempfile.TemporaryDirectory() as tmp:
            bin_dir = Path(tmp) / "bin"
            bin_dir.mkdir()
            gh = bin_dir / "gh"
            gh.write_text(_STATUS_GH.format(python=sys.executable), encoding="utf-8")
            gh.chmod(gh.stat().st_mode | stat.S_IXUSR)
            fixture = Path(tmp) / "data.json"
            fixture.write_text(json.dumps(data), encoding="utf-8")
            env = {**os.environ, "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}", "FAKE_GH_DATA": str(fixture)}
            return subprocess.run([_BASH, str(_SCRIPTS / "pr-codex-status.sh"), "5"], env=env, capture_output=True,
                                  text=True, encoding="utf-8", timeout=60)

    def verdict(self, data: dict) -> str:
        r = self.run_status(data)
        self.assertEqual(r.returncode, 0, r.stderr)
        lines = [line for line in r.stdout.splitlines() if line.startswith("Codex verdict:")]
        self.assertEqual(len(lines), 1, r.stdout)
        return lines[0]

    def cycle_and_verdict(self, data: dict) -> tuple[str, str]:
        """`latest cycle:` の行と `Codex verdict:` の行を返す。"""
        r = self.run_status(data)
        self.assertEqual(r.returncode, 0, r.stderr)
        cycle = [line for line in r.stdout.splitlines() if line.startswith("latest cycle:")]
        verdict = [line for line in r.stdout.splitlines() if line.startswith("Codex verdict:")]
        self.assertEqual((len(cycle), len(verdict)), (1, 1), r.stdout)
        return cycle[0], verdict[0]

    @staticmethod
    def base(**over) -> dict:
        data = {
            "repos/o/r/issues/5/comments": [
                {"id": 1, "body": "@codex review", "created_at": "2026-01-02T00:00:00Z", "user": _ME},
            ],
            "repos/o/r/issues/5/reactions": [
                # 前のサイクルの 👍 が PR body に残っている
                {"content": "+1", "created_at": "2026-01-01T00:00:00Z", "user": _BOT},
            ],
            "repos/o/r/issues/comments/1/reactions": [],
            "repos/o/r/pulls/5/reviews": [],
            "repos/o/r/pulls/5/comments": [],
            "repos/o/r/pulls/5": {"created_at": "2025-12-31T00:00:00Z", "head": {"sha": "abc1234"}},
            "repos/o/r/commits/abc1234": {"commit": {"committer": {"date": "2026-01-01T12:00:00Z"}}},
        }
        data.update(over)
        return data

    def test_old_thumbs_up_does_not_pass_a_new_cycle(self):
        self.assertIn("NO REACTION", self.verdict(self.base()))
        eyes = [{"content": "eyes", "created_at": "2026-01-02T00:01:00Z", "user": _BOT}]
        self.assertIn("PROCESSING", self.verdict(self.base(**{"repos/o/r/issues/comments/1/reactions": eyes})))

    def test_new_cycle_results(self):
        up = [{"content": "+1", "created_at": "2026-01-02T00:05:00Z", "user": _BOT}]
        self.assertIn("PASSED", self.verdict(self.base(**{"repos/o/r/issues/comments/1/reactions": up})))
        review = [{"id": 9, "submitted_at": "2026-01-02T00:05:00Z", "state": "COMMENTED", "commit_id": "abc", "user": _BOT}]
        self.assertIn("REVIEWED", self.verdict(self.base(**{"repos/o/r/pulls/5/reviews": review})))

    def test_reactions_on_other_surfaces_count(self):
        # 最新サイクルの 👍 が trigger 以外のコメントや inline comment に付いても拾う
        up = [{"content": "+1", "created_at": "2026-01-02T00:05:00Z", "user": _BOT}]
        old = [{"content": "+1", "created_at": "2026-01-01T00:05:00Z", "user": _BOT}]
        comments = [*self.base()["repos/o/r/issues/5/comments"],
                    {"id": 7, "body": "summary", "created_at": "2026-01-02T00:00:30Z", "user": _ME}]
        self.assertIn("PASSED", self.verdict(self.base(**{
            "repos/o/r/issues/5/comments": comments, "repos/o/r/issues/comments/7/reactions": up})))
        inline = [{"id": 8, "created_at": "2026-01-01T00:00:00Z", "commit_id": "abc", "path": "x", "line": 1, "body": "b"}]
        self.assertIn("PASSED", self.verdict(self.base(**{
            "repos/o/r/pulls/5/comments": inline, "repos/o/r/pulls/comments/8/reactions": up})))
        # 前のサイクルのものは数えない
        self.assertIn("NO REACTION", self.verdict(self.base(**{
            "repos/o/r/pulls/5/comments": inline, "repos/o/r/pulls/comments/8/reactions": old})))

    def test_push_after_review_is_stale(self):
        # 👍 の後に commit を push したら、再 trigger するまで PASSED にしない
        up = [{"content": "+1", "created_at": "2026-01-02T00:05:00Z", "user": _BOT}]
        pushed = {"repos/o/r/issues/comments/1/reactions": up,
                  "repos/o/r/commits/abc1234": {"commit": {"committer": {"date": "2026-01-02T00:10:00Z"}}}}
        self.assertIn("STALE", self.verdict(self.base(**pushed)))
        # 最新の head に対する Codex の review があれば古くない
        review = [{"id": 9, "submitted_at": "2026-01-02T00:20:00Z", "state": "COMMENTED", "commit_id": "abc1234", "user": _BOT}]
        self.assertIn("REVIEWED", self.verdict(self.base(**pushed, **{"repos/o/r/pulls/5/reviews": review})))

    def test_requested_head_decides_staleness(self):
        # 依頼時の head (サマリの書き添え) と現在の head が違えば、commit の日時が古くても STALE
        up = [{"content": "+1", "created_at": "2026-01-02T00:05:00Z", "user": _BOT}]
        def with_marker(sha):
            summary = {"id": 0, "body": f"R1 対応\n\n<!-- codex-review-head: {sha} -->",
                       "created_at": "2026-01-01T23:59:59Z", "user": _ME}
            return self.base(**{"repos/o/r/issues/5/comments": [summary, *self.base()["repos/o/r/issues/5/comments"]],
                                "repos/o/r/issues/comments/1/reactions": up})
        self.assertIn("STALE", self.verdict(with_marker("def5678")))
        self.assertIn("PASSED", self.verdict(with_marker("abc1234")))

    def test_same_second_error_counts(self):
        comments = self.base()["repos/o/r/issues/5/comments"]
        err = {"id": 2, "body": "Unknown error", "created_at": "2026-01-02T00:00:00Z", "user": _BOT}
        self.assertIn("ERROR", self.verdict(self.base(**{"repos/o/r/issues/5/comments": [*comments, err]})))

    def test_instant_reaction_on_trigger_counts(self):
        # trigger と同じ秒に付いた trigger への 👍 も数える
        up = [{"content": "+1", "created_at": "2026-01-02T00:00:00Z", "user": _BOT}]
        self.assertIn("PASSED", self.verdict(self.base(**{"repos/o/r/issues/comments/1/reactions": up})))

    def test_errors_only_from_the_connector(self):
        comments = self.base()["repos/o/r/issues/5/comments"]
        codex_err = {"id": 2, "body": "Unknown error", "created_at": "2026-01-02T00:01:00Z", "user": _BOT}
        ci_ok = {"id": 3, "body": "build ok", "created_at": "2026-01-02T00:02:00Z", "user": _CI}
        ci_limit = {"id": 4, "body": "rate limit exceeded", "created_at": "2026-01-02T00:03:00Z", "user": _CI}
        # 後から来た他の bot のコメントで Codex のエラーが隠れない
        self.assertIn("ERROR", self.verdict(self.base(**{"repos/o/r/issues/5/comments": [*comments, codex_err, ci_ok]})))
        # 他の bot の rate limit を Codex のエラーと取り違えない
        self.assertIn("NO REACTION", self.verdict(self.base(**{"repos/o/r/issues/5/comments": [*comments, ci_limit]})))

    # --- 応答を待たずに再 trigger した: 前の依頼への応答が、最新の trigger より後に届く ---------------

    @classmethod
    def two_triggers(cls, prev=(), last=(), last_marker="bbb2222", reviews=(), **over) -> dict:
        """aaa1111 の依頼 (サマリ 1 + trigger 2) の処理中に bbb2222 を push し、再 trigger した (サマリ 3 + trigger 4)。"""
        def summary(cid, at, sha):
            body = f"R{cid}\n\n<!-- codex-review-head: {sha} -->" if sha else f"R{cid}"
            return {"id": cid, "body": body, "created_at": at, "user": _ME}
        data = cls.base(**{
            "repos/o/r/pulls/5": {"created_at": "2025-12-31T00:00:00Z", "head": {"sha": "bbb2222"}},
            "repos/o/r/commits/bbb2222": {"commit": {"committer": {"date": "2026-01-02T00:02:00Z"}}},
            "repos/o/r/issues/5/comments": [
                summary(1, "2026-01-02T00:00:00Z", "aaa1111"),
                {"id": 2, "body": "@codex review", "created_at": "2026-01-02T00:00:00Z", "user": _ME},
                summary(3, "2026-01-02T00:03:00Z", last_marker),
                {"id": 4, "body": "@codex review", "created_at": "2026-01-02T00:03:00Z", "user": _ME},
            ],
            "repos/o/r/issues/comments/2/reactions": list(prev),
            "repos/o/r/issues/comments/3/reactions": [],
            "repos/o/r/issues/comments/4/reactions": list(last),
            "repos/o/r/pulls/5/reviews": list(reviews),
        })
        data.update(over)
        return data

    def test_late_thumbs_up_for_previous_trigger_does_not_pass_new_head(self):
        prev = [_PREV_EYES, _PREV_UP_LATE]
        self.assertIn("PROCESSING", self.verdict(self.two_triggers(prev, [_LAST_EYES])))
        # 最新の trigger にまだ reaction が無いときも、前の trigger への 👍 は数えない
        self.assertIn("NO REACTION", self.verdict(self.two_triggers(prev, [])))
        # 最新の依頼に 👍 が付けば PASSED
        self.assertIn("PASSED", self.verdict(self.two_triggers(prev, [_LAST_EYES, _LAST_UP])))

    def test_late_thumbs_up_on_non_trigger_request_before_latest_trigger(self):
        # 前の依頼が完全一致でない手書きのコメント (trigger と数えない)。最新の trigger がまだ無反応の間に、
        # その依頼への 👍 が届いても、最新の trigger より前のコメントへの reaction なので数えない
        data = self.two_triggers([], [])
        self.assertEqual(data["repos/o/r/issues/5/comments"][1]["id"], 2)
        data["repos/o/r/issues/5/comments"][1]["body"] = "@codex review please"
        data["repos/o/r/issues/comments/2/reactions"] = [_PREV_EYES, _PREV_UP_LATE]
        self.assertIn("NO REACTION", self.verdict(data))
        # 最新の trigger より後のコメントに付いた 👍 は数える
        data["repos/o/r/issues/5/comments"].append({"id": 6, "body": "note", "created_at": "2026-01-02T00:04:00Z", "user": _ME})
        data["repos/o/r/issues/comments/6/reactions"] = [_LAST_UP]
        self.assertIn("PASSED", self.verdict(data))

    def test_comment_reactions_count_without_trigger(self):
        # trigger が無い (初回の自動レビュー) ときは、issue comment は id で絞らずに全部見る
        first = {"repos/o/r/issues/5/comments": [{"id": 7, "body": "note", "created_at": "2025-12-31T01:00:00Z", "user": _ME}],
                 "repos/o/r/issues/5/reactions": [],
                 "repos/o/r/issues/comments/7/reactions": [_react("+1", "2026-01-02T00:05:00Z")],
                 "repos/o/r/commits/abc1234": {"commit": {"committer": {"date": "2025-12-30T00:00:00Z"}}}}
        self.assertIn("PASSED", self.verdict(self.base(**first)))

    def test_late_review_for_previous_head(self):
        late = [_review("aaa1111", "2026-01-02T00:05:00Z")]
        self.assertIn("PROCESSING", self.verdict(self.two_triggers([_PREV_EYES], [_LAST_EYES], reviews=late)))
        self.assertIn("NO REACTION", self.verdict(self.two_triggers([_PREV_EYES], [], reviews=late)))
        # 最新の依頼が 👍 でも、前の head への review の指摘はまだ読まれていないので PASSED にしない
        r = self.run_status(self.two_triggers([_PREV_EYES], [_LAST_EYES, _LAST_UP], reviews=late))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("Codex verdict: REVIEWED (最新の依頼は 👍 だが", r.stdout)
        self.assertIn("Codex reviews=0 (+ 依頼時より前の head への review 1 件)", r.stdout)
        # 依頼時の head への review は最新サイクルの review
        mine = [_review("bbb2222", "2026-01-02T00:05:00Z")]
        self.assertIn("REVIEWED (最新サイクルの review あり",
                      self.verdict(self.two_triggers([_PREV_EYES], [_LAST_EYES], reviews=mine)))

    def test_review_on_current_or_requested_head_is_latest(self):
        # 依頼の後に push した head (ccc3333) を Codex が review した: 依頼時の head とは違うが、現在の head への review
        pushed = {"repos/o/r/pulls/5": {"created_at": "2025-12-31T00:00:00Z", "head": {"sha": "ccc3333"}},
                  "repos/o/r/commits/ccc3333": {"commit": {"committer": {"date": "2026-01-02T00:04:00Z"}}}}
        on_head = [_review("ccc3333", "2026-01-02T00:06:00Z")]
        self.assertIn("REVIEWED (最新サイクルの review あり",
                      self.verdict(self.two_triggers([], [_LAST_EYES], reviews=on_head, **pushed)))
        # 依頼の後に、head を review 済みの commit (ccc3333) に戻した: 依頼時の head (bbb2222) への review も最新の依頼の結果
        back = {"repos/o/r/pulls/5": {"created_at": "2025-12-31T00:00:00Z", "head": {"sha": "ccc3333"}},
                "repos/o/r/commits/ccc3333": {"commit": {"committer": {"date": "2026-01-01T00:00:00Z"}}}}
        reviews = [_review("ccc3333", "2026-01-01T06:00:00Z", rid=8), _review("bbb2222", "2026-01-02T00:05:00Z")]
        self.assertIn("REVIEWED (最新サイクルの review あり",
                      self.verdict(self.two_triggers([], [_LAST_EYES], reviews=reviews, **back)))

    def test_pr_body_reaction_counts_only_without_trigger(self):
        late_body = [_react("+1", "2026-01-02T00:05:00Z")]
        # trigger があるときは、PR body に後から付いた 👍 (自動レビューの結果) を最新の依頼の結果と読まない
        self.assertIn("NO REACTION", self.verdict(self.base(**{"repos/o/r/issues/5/reactions": late_body})))
        # trigger が無い (初回の自動レビュー) ときは PR body の reaction で判定する
        first = {"repos/o/r/issues/5/comments": [],
                 "repos/o/r/commits/abc1234": {"commit": {"committer": {"date": "2025-12-30T00:00:00Z"}}}}
        self.assertIn("PASSED", self.verdict(self.base(**first, **{"repos/o/r/issues/5/reactions": late_body})))
        eyes = [_react("eyes", "2025-12-31T00:01:00Z")]
        self.assertIn("PROCESSING", self.verdict(self.base(**first, **{"repos/o/r/issues/5/reactions": eyes})))

    def test_latest_trigger_reactions_decide_when_present(self):
        # 最新の trigger に Codex の 👀 があれば、ほかの surface に付いた 👍 で PASSED にしない
        eyes = {"repos/o/r/issues/comments/1/reactions": [_react("eyes", "2026-01-02T00:01:00Z")]}
        up = [_react("+1", "2026-01-02T00:05:00Z")]
        comments = [*self.base()["repos/o/r/issues/5/comments"],
                    {"id": 7, "body": "summary", "created_at": "2026-01-02T00:00:30Z", "user": _ME}]
        self.assertIn("PROCESSING", self.verdict(self.base(**eyes, **{
            "repos/o/r/issues/5/comments": comments, "repos/o/r/issues/comments/7/reactions": up})))
        inline = [{"id": 8, "created_at": "2026-01-01T00:00:00Z", "commit_id": "abc", "path": "x", "line": 1, "body": "b"}]
        self.assertIn("PROCESSING", self.verdict(self.base(**eyes, **{
            "repos/o/r/pulls/5/comments": inline, "repos/o/r/pulls/comments/8/reactions": up})))

    def test_no_verdict_when_latest_trigger_reactions_cannot_be_read(self):
        # 最新の trigger の reaction が取れないときは、ほかの surface の 👍 で PASSED と出さずに止まる
        comments = [*self.base()["repos/o/r/issues/5/comments"],
                    {"id": 7, "body": "summary", "created_at": "2026-01-02T00:00:30Z", "user": _ME}]
        r = self.run_status(self.base(**{
            "repos/o/r/issues/comments/1/reactions": "__gh_error__",
            "repos/o/r/issues/5/comments": comments,
            "repos/o/r/issues/comments/7/reactions": [_react("+1", "2026-01-02T00:05:00Z")],
        }))
        self.assertNotEqual(r.returncode, 0)
        self.assertNotIn("Codex verdict:", r.stdout)

    # --- 依頼時の head の書き添えは、最新のサイクルの中だけを見る ------------------------------

    def test_marker_only_from_latest_cycle(self):
        up = [_LAST_EYES, _LAST_UP]
        # 最新のサイクルのサマリに書き添えが無い: 前のサイクルの書き添え (aaa1111) と比べず、commit の日時で判定する
        self.assertIn("PASSED", self.verdict(self.two_triggers([], up, last_marker=None)))
        late_commit = {"repos/o/r/commits/bbb2222": {"commit": {"committer": {"date": "2026-01-02T00:04:00Z"}}}}
        self.assertIn("STALE (最新の review 依頼より後に head が更新された: commit 日時",
                      self.verdict(self.two_triggers([], up, last_marker=None, **late_commit)))
        # 手で trigger した (サマリも書き添えも無い)
        manual = self.two_triggers([], up)
        manual["repos/o/r/issues/5/comments"] = [c for c in manual["repos/o/r/issues/5/comments"] if c["id"] != 3]
        self.assertEqual(len(manual["repos/o/r/issues/5/comments"]), 3)
        self.assertIn("PASSED", self.verdict(manual))
        # 最新のサイクルの書き添えが現在の head と違えば、commit の日時が古くても STALE
        self.assertIn("依頼時 ccc3333", self.verdict(self.two_triggers([], up, last_marker="ccc3333")))

    def test_no_pass_when_head_date_unreadable_without_marker(self):
        # 依頼時の head が分からず、head の commit 日時も取れない: 依頼の後の push を見分けられないので PASSED にしない
        stale = "STALE (最新の review 依頼より後に head が更新された: 依頼時の head も head の commit 日時も取れない"
        up = [_LAST_EYES, _LAST_UP]
        unreadable = {"repos/o/r/commits/bbb2222": "__gh_error__"}
        self.assertIn(stale, self.verdict(self.two_triggers([], up, last_marker=None, **unreadable)))
        # trigger が 1 つで書き添えが無い (手で trigger した)
        self.assertIn(stale, self.verdict(self.base(**{
            "repos/o/r/issues/comments/1/reactions": [_react("+1", "2026-01-02T00:05:00Z")],
            "repos/o/r/commits/abc1234": "__gh_error__"})))
        # trigger が無い初回
        self.assertIn(stale, self.verdict(self.base(**{
            "repos/o/r/issues/5/comments": [], "repos/o/r/issues/5/reactions": [_react("+1", "2026-01-02T00:05:00Z")],
            "repos/o/r/commits/abc1234": "__gh_error__"})))
        # 依頼時の head が分かれば、commit 日時が取れなくても sha で判定する
        self.assertIn("PASSED", self.verdict(self.two_triggers([], up, **unreadable)))

    def test_commit_date_judgement_is_shown(self):
        # 依頼時の head が分からず commit の日時で STALE を判定したときは、latest cycle の行にそう出す (verdict は変えない)
        note = " / 依頼時の head 不明: commit 日時で判定"
        up = [_LAST_EYES, _LAST_UP]
        late_commit = {"repos/o/r/commits/bbb2222": {"commit": {"committer": {"date": "2026-01-02T00:04:00Z"}}}}
        first = {"repos/o/r/issues/5/comments": [], "repos/o/r/issues/5/reactions": [_react("+1", "2026-01-02T00:05:00Z")],
                 "repos/o/r/commits/abc1234": {"commit": {"committer": {"date": "2025-12-30T00:00:00Z"}}}}
        shown = {
            "書き添えの無いサイクルで PASSED": (self.two_triggers([], up, last_marker=None), "PASSED"),
            "書き添えの無いサイクルで STALE": (self.two_triggers([], up, last_marker=None, **late_commit), "STALE"),
            "trigger の無い初回": (self.base(**first), "PASSED"),
        }
        for label, (data, verdict) in shown.items():
            with self.subTest(label):
                cycle, line = self.cycle_and_verdict(data)
                self.assertTrue(cycle.endswith(note), cycle)
                self.assertTrue(line.startswith(f"Codex verdict: {verdict} "), line)
        not_shown = {
            "書き添えが現在の head": self.two_triggers([], up),
            "書き添えが別の head": self.two_triggers([], up, last_marker="ccc3333"),
            "commit 日時が取れない": self.two_triggers([], up, last_marker=None, **{"repos/o/r/commits/bbb2222": "__gh_error__"}),
            "現在の head への review がある": self.two_triggers([], up, last_marker=None, reviews=[_review("bbb2222", "2026-01-02T00:05:00Z")]),
        }
        for label, data in not_shown.items():
            with self.subTest(label):
                cycle, _ = self.cycle_and_verdict(data)
                self.assertNotIn("commit 日時で判定", cycle)

    def test_marker_after_latest_trigger_is_not_used(self):
        # 次の依頼のサマリ (bbb2222) を投稿し、まだ trigger していない: 最新の trigger は aaa1111 への依頼のまま
        data = self.two_triggers([_PREV_EYES, _react("+1", "2026-01-02T00:01:00Z")])
        data["repos/o/r/issues/5/comments"] = data["repos/o/r/issues/5/comments"][:3]
        self.assertEqual([c["id"] for c in data["repos/o/r/issues/5/comments"]], [1, 2, 3])
        self.assertIn("依頼時 aaa1111", self.verdict(data))

    def test_cycle_follows_comment_ids_not_api_order(self):
        # 仮定するのは「comment の id は投稿順に増える」ことだけで、API が返す並び順には頼らない。
        # 1 回目の trigger スクリプトがサマリ (ccc3333) の投稿後に失敗し、bbb2222 でやり直した
        comments = [
            {"id": 1, "body": "R1\n\n<!-- codex-review-head: aaa1111 -->", "created_at": "2026-01-02T00:00:00Z", "user": _ME},
            {"id": 2, "body": "@codex review", "created_at": "2026-01-02T00:00:00Z", "user": _ME},
            {"id": 3, "body": "R2\n\n<!-- codex-review-head: ccc3333 -->", "created_at": "2026-01-02T00:02:30Z", "user": _ME},
            {"id": 4, "body": "R2\n\n<!-- codex-review-head: bbb2222 -->", "created_at": "2026-01-02T00:03:00Z", "user": _ME},
            {"id": 5, "body": "@codex review", "created_at": "2026-01-02T00:03:00Z", "user": _ME},
        ]
        data = self.base(**{
            "repos/o/r/pulls/5": {"created_at": "2025-12-31T00:00:00Z", "head": {"sha": "bbb2222"}},
            "repos/o/r/commits/bbb2222": {"commit": {"committer": {"date": "2026-01-02T00:02:00Z"}}},
            "repos/o/r/issues/5/comments": comments[::-1],
            "repos/o/r/issues/comments/5/reactions": [_LAST_EYES, _LAST_UP],
        })
        self.assertIn("PASSED", self.verdict(data))

    # --- trigger の本文: 前後の空白は落として比べ、ほかの語を含むコメントは数えない --------------------

    def with_trigger_bodies(self, prev_body: str, last_body: str, prev=(), last=()) -> dict:
        data = self.two_triggers(prev, last)
        comments = data["repos/o/r/issues/5/comments"]
        self.assertEqual([c["id"] for c in comments], [1, 2, 3, 4])
        comments[1]["body"] = prev_body
        comments[3]["body"] = last_body
        return data

    def test_trigger_with_surrounding_whitespace_is_recognized(self):
        # 手で投稿した @codex review の前後に空白・改行がある: 最新の trigger と読み、そのサイクル (書き添え bbb2222) で判定する。
        # 完全一致だけを見ると、前の依頼 (書き添え aaa1111) のまま STALE と出ていた
        bodies = {
            "末尾に改行": "@codex review\n",
            "末尾に空白": "@codex review ",
            "末尾に CRLF": "@codex review\r\n",
            "先頭に空白": " @codex review",
            "前後にタブと改行": "\t@codex review\n\n",
        }
        for label, body in bodies.items():
            for prev_label, prev_body in (("前の trigger は完全一致", "@codex review"), ("前の trigger も空白付き", "@codex review \n")):
                with self.subTest(label, prev=prev_label):
                    data = self.with_trigger_bodies(prev_body, body, [_PREV_EYES, _PREV_UP_LATE], [_LAST_EYES])
                    r = self.run_status(data)
                    self.assertEqual(r.returncode, 0, r.stderr)
                    self.assertIn("latest cycle: since 2026-01-02T00:03:00Z ", r.stdout)
                    self.assertIn("Codex verdict: PROCESSING ", r.stdout)
                    # 冒頭の表示も trigger として扱う (issue comment の一覧に出さず、最新の trigger の欄に出す)
                    self.assertIn("[last @codex review comment 4]", r.stdout)
                    self.assertNotIn("  comment 4:", r.stdout)
                    self.assertNotIn("  comment 2:", r.stdout)
                    data["repos/o/r/issues/comments/4/reactions"] = [_LAST_EYES, _LAST_UP]
                    self.assertIn("Codex verdict: PASSED ", self.verdict(data))

    def test_trigger_with_other_words_is_not_recognized(self):
        # 本文にほかの語があるコメントは従来どおり trigger と数えない (全角空白・改ページ・語の間の空白も)。
        # 最新の trigger は comment 2 (書き添え aaa1111) のままなので、現在の head bbb2222 は STALE
        bodies = {
            "後ろに語": "@codex review please",
            "前に語": "please @codex review",
            "語の間に 2 つの空白": "@codex  review",
            "語の間が改行": "@codex\nreview",
            "大文字": "@Codex review",
            "句点": "@codex review.",
            "コード表記": "`@codex review`",
            "2 行目に語": "@codex review\nthanks",
            "長い語": "@codex reviewer",
            "末尾に全角空白": "@codex review　",
            "末尾に改ページ": "@codex review\f",
            "末尾に垂直タブ": "@codex review\v",
            "末尾に NBSP": "@codex review ",
        }
        for label, body in bodies.items():
            with self.subTest(label):
                data = self.with_trigger_bodies("@codex review", body, [_PREV_EYES], [_LAST_EYES, _LAST_UP])
                cycle, line = self.cycle_and_verdict(data)
                self.assertIn("since 2026-01-02T00:00:00Z ", cycle)
                self.assertIn("依頼時 aaa1111", line)

    def test_trigger_body_that_is_not_a_string_does_not_stop_jq(self):
        # 本文が文字列でないコメントが API の並びの先頭にあっても、trigger の読み取りが止まらない
        data = self.two_triggers([], [_LAST_EYES, _LAST_UP])
        comments = data["repos/o/r/issues/5/comments"]
        for label, body in (("null", None), ("数値", 5)):
            with self.subTest(label):
                data["repos/o/r/issues/5/comments"] = [{"id": 5, "body": body, "created_at": "2026-01-02T00:04:00Z", "user": _ME},
                                                       *comments]
                cycle, line = self.cycle_and_verdict(data)
                self.assertIn("since 2026-01-02T00:03:00Z ", cycle)
                self.assertTrue(line.startswith("Codex verdict: PASSED "), line)

    def test_null_body_in_latest_cycle_does_not_pass(self):
        # 本文が null のコメントが最新のサイクルにあると、jq の断片が途中で止まる。偽の gh は本物の gh と同じく --jq の失敗を
        # 終了コードで返す (仮定) ので、スクリプトは verdict を出さずに止まる。途中までの出力で PASSED と出してはいけない
        data = self.two_triggers([], [_LAST_EYES, _LAST_UP])
        self.assertTrue(self.verdict(data).startswith("Codex verdict: PASSED "))  # 対照: 本文が null でなければ PASSED
        comments = data["repos/o/r/issues/5/comments"]
        null_me = {"id": 3, "body": None, "created_at": "2026-01-02T00:03:00Z", "user": _ME}
        null_bot = {"id": 5, "body": None, "created_at": "2026-01-02T00:04:00Z", "user": _BOT}
        cases = {
            "前の trigger と最新の trigger の間の本文が null": [comments[0], comments[1], null_me, comments[3]],
            "最新の trigger より後の Codex のコメントの本文が null": [*comments, null_bot],
        }
        for label, with_null in cases.items():
            with self.subTest(label):
                self.assertEqual(len(with_null), 4 if "間" in label else 5)
                r = self.run_status({**data, "repos/o/r/issues/5/comments": with_null})
                self.assertNotEqual(r.returncode, 0, r.stdout)
                self.assertNotIn("Codex verdict:", r.stdout)

    # --- 最新の trigger より後に届いたエラーは、前の依頼へのものかもしれない --------------------------

    def error_lines(self, data: dict) -> list:
        r = self.run_status(data)
        self.assertEqual(r.returncode, 0, r.stderr)
        lines = r.stdout.splitlines()
        verdicts = [i for i, line in enumerate(lines) if line.startswith("Codex verdict:")]
        self.assertEqual(len(verdicts), 1, r.stdout)
        i = verdicts[0]
        tail = lines[i:]
        end = tail.index("") if "" in tail else len(tail)
        return tail[:end]

    def test_error_after_latest_trigger_may_be_for_an_earlier_request(self):
        # エラーのコメントには、どの依頼への応答かが無い。前の依頼 (trigger 2) へのエラーが最新の trigger 4 の後に届いた形と、
        # 最新の依頼へのエラーの形は同じデータになるので、ERROR のまま「前の依頼へのエラーかもしれない」と出す
        err = {"id": 5, "body": "Something went wrong", "created_at": "2026-01-02T00:04:00Z", "user": _BOT}
        note = "  前の依頼 ({}) へのエラーかもしれない (コメントからはどの依頼への応答か決められない)。最新の @codex review (comment {}) への Codex の reaction: {}"
        cases = {
            "trigger 2 つ・最新は 👀": (self.two_triggers([_PREV_EYES], [_LAST_EYES]), "1 つ前の @codex review (comment 2) など", 4, "eyes"),
            # 最新の依頼が 👍 でも PASSED にはしない (エラーがどの依頼のものか決められない)
            "trigger 2 つ・最新は 👍": (self.two_triggers([_PREV_EYES], [_LAST_EYES, _LAST_UP]), "1 つ前の @codex review (comment 2) など", 4, "+1 eyes"),
            "trigger 2 つ・最新は無反応": (self.two_triggers([_PREV_EYES], []), "1 つ前の @codex review (comment 2) など", 4, "なし"),
            "trigger 1 つ": (self.base(), "PR 作成時の自動レビューなど", 1, "なし"),
        }
        for label, (data, earlier, last_id, reacts) in cases.items():
            with self.subTest(label):
                data["repos/o/r/issues/5/comments"] = [*data["repos/o/r/issues/5/comments"], err]
                lines = self.error_lines(data)
                self.assertEqual(len(lines), 3, lines)
                self.assertTrue(lines[0].startswith("Codex verdict: ERROR "), lines)
                self.assertEqual(lines[1], "  Something went wrong")
                self.assertEqual(lines[2], note.format(earlier, last_id, reacts))
        # trigger が無い (PR 作成時の自動レビューへのエラー): 前の依頼は無いので注記を出さない
        first = self.base(**{"repos/o/r/issues/5/comments": [{**err, "id": 1, "created_at": "2025-12-31T00:05:00Z"}]})
        lines = self.error_lines(first)
        self.assertEqual(len(lines), 2, lines)
        self.assertTrue(lines[0].startswith("Codex verdict: ERROR "), lines)

    # --- trigger が無い PR を draft で作り、commit を足してから ready にした ----------------------

    @classmethod
    def draft_then_ready(cls, head_at="2026-01-02T00:00:00Z", **over) -> dict:
        """draft で PR を作り (01-01)、commit を足して (head_at) ready にした (01-03)。Codex は PR body に 👍 を付けた。"""
        data = cls.base(**{
            "repos/o/r/issues/5/comments": [],
            "repos/o/r/issues/5/reactions": [_react("+1", "2026-01-03T00:05:00Z")],
            "repos/o/r/pulls/5": {"created_at": "2026-01-01T00:00:00Z", "head": {"sha": "abc1234"}},
            "repos/o/r/commits/abc1234": {"commit": {"committer": {"date": head_at}}},
            "repos/o/r/issues/5/events": [{"event": "ready_for_review", "created_at": "2026-01-03T00:00:00Z"}],
        })
        data.update(over)
        return data

    def trigger_comments(self, head: str, first_id: int, at: str) -> list:
        """pr-codex-trigger.sh を (サマリなしで) 実際に流し、投稿された 2 つのコメントを issue comment の形で返す。"""
        with tempfile.TemporaryDirectory() as tmp:
            bin_dir = Path(tmp) / "bin"
            bin_dir.mkdir()
            gh = bin_dir / "gh"
            gh.write_text(_FAKE_GH.format(python=sys.executable), encoding="utf-8")
            gh.chmod(gh.stat().st_mode | stat.S_IXUSR)
            log = Path(tmp) / "gh.log"
            env = {**os.environ, "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}", "FAKE_GH_LOG": str(log),
                   "FAKE_HEAD": head}
            r = subprocess.run([_BASH, str(_SCRIPTS / "pr-codex-trigger.sh"), "5"], env=env, capture_output=True,
                               text=True, encoding="utf-8", timeout=60)
            self.assertEqual(r.returncode, 0, r.stderr)
            calls = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]
        posted = [c for c in calls if c[:2] == ["pr", "comment"]]
        self.assertEqual([len(c) for c in posted], [5, 5], calls)
        return [{"id": first_id + i, "body": c[4], "created_at": at, "user": _ME} for i, c in enumerate(posted)]

    def test_draft_then_ready_stays_stale_without_trigger(self):
        # trigger が無いときの基準は PR を作った時刻。draft のうちに足した commit は、ready の後の 👍 だけでは
        # STALE のまま (ready の event は見ない。ready より前に作った commit を ready の後に push した場合と
        # commit の日時では区別できないため)
        self.assertIn("STALE (最新の review 依頼より後に head が更新された: commit 日時 2026-01-02",
                      self.verdict(self.draft_then_ready()))

    def test_draft_then_ready_passes_after_trigger_with_head(self):
        # 手順: ready にした後に pr-codex-trigger.sh で依頼を出す。書き添えた head (現在の head) への 👍 で PASSED
        comments = self.trigger_comments("abc1234", 1, "2026-01-03T00:01:00Z")
        self.assertEqual([c["id"] for c in comments], [1, 2])
        self.assertEqual(comments[1]["body"], "@codex review")
        self.assertIn("<!-- codex-review-head: abc1234 -->", comments[0]["body"])
        data = self.draft_then_ready(**{"repos/o/r/issues/5/comments": comments})
        # 依頼の直後: ready の前に付いたかもしれない PR body の 👍 は数えない
        self.assertIn("NO REACTION", self.verdict(data))
        data["repos/o/r/issues/comments/2/reactions"] = [_react("eyes", "2026-01-03T00:01:10Z"),
                                                         _react("+1", "2026-01-03T00:08:00Z")]
        cycle, line = self.cycle_and_verdict(data)
        self.assertTrue(line.startswith("Codex verdict: PASSED "), line)
        self.assertNotIn("commit 日時で判定", cycle)
        # 依頼の後に push した head は、commit の日時が依頼より前でも STALE (書き添えの sha で判定する)
        pushed = {**data, "repos/o/r/pulls/5": {"created_at": "2026-01-01T00:00:00Z", "head": {"sha": "ddd4444"}},
                  "repos/o/r/commits/ddd4444": {"commit": {"committer": {"date": "2026-01-02T12:00:00Z"}}}}
        self.assertIn("依頼時 abc1234 → 現在 ddd4444", self.verdict(pushed))


if __name__ == "__main__":
    unittest.main()
