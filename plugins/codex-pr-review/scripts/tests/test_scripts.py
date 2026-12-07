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
        # パスに見える引数でファイルが無いときは、gh を呼ばずに exit 2 で止まる (パスの文字列を PR に
        # 投稿しない)。各ケースは「パスに見える」条件のうち 1 つだけに当たる形にしてある
        self.env["FAKE_HEAD"] = "abc123def456"
        (self.tmp / "dir.md").mkdir()
        cases = {
            "/ で始まる": str(self.tmp / "r3_summary"),
            "/ で始まり空白を含む": str(self.tmp / "my notes" / "r3"),
            "ディレクトリ": str(self.tmp / "dir.md"),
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
        # パスに見えない本文は従来どおりそのまま投稿する
        self.env["FAKE_HEAD"] = "abc123def456"
        cases = {
            "/ を含むが空白なし・拡張子なし": "R1/R2対応",
            "空白を含み .md で終わる": "see notes.md",
            "複数行で / で始まる": "/simplify の結果\n- 2 件直した",
            "版番号": "v0.1.2",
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

    # --- trigger が無い PR を draft で作り、commit を足してから ready にした ----------------------

    @classmethod
    def draft_then_ready(cls, events, head_at="2026-01-02T00:00:00Z", **over) -> dict:
        """draft で PR を作り (01-01)、commit を足して (head_at) ready にした。Codex は PR body に 👍 を付けた。"""
        data = cls.base(**{
            "repos/o/r/issues/5/comments": [],
            "repos/o/r/issues/5/reactions": [_react("+1", "2026-01-03T00:05:00Z")],
            "repos/o/r/pulls/5": {"created_at": "2026-01-01T00:00:00Z", "head": {"sha": "abc1234"}},
            "repos/o/r/commits/abc1234": {"commit": {"committer": {"date": head_at}}},
            "repos/o/r/issues/5/events": events,
        })
        data.update(over)
        return data

    def test_draft_then_ready_uses_ready_time(self):
        ready = {"event": "ready_for_review", "created_at": "2026-01-03T00:00:00Z"}
        self.assertIn("PASSED", self.verdict(self.draft_then_ready([{"event": "labeled", "created_at": "2026-01-01T01:00:00Z"}, ready])))
        # ready にした後に push した commit は STALE
        self.assertIn("STALE", self.verdict(self.draft_then_ready([ready], head_at="2026-01-03T00:01:00Z")))
        # ready の event が無い・取れないときは PR を作った時刻で判定する (draft でなく作った PR と区別できない)
        self.assertIn("STALE", self.verdict(self.draft_then_ready([])))
        self.assertIn("STALE", self.verdict(self.draft_then_ready("__gh_error__")))

    def test_ready_time_only_for_pr_created_as_draft(self):
        # draft でなく作った PR に commit を足し、draft に戻して ready にした: 基準は PR を作った時刻のまま
        events = [{"event": "convert_to_draft", "created_at": "2026-01-02T06:00:00Z"},
                  {"event": "ready_for_review", "created_at": "2026-01-03T00:00:00Z"}]
        self.assertIn("STALE", self.verdict(self.draft_then_ready(events)))
        # 最初の ready より後の commit は、draft に戻して ready にし直しても STALE (event の並び順にも頼らない)
        events = [{"event": "ready_for_review", "created_at": "2026-01-03T00:00:00Z"},
                  {"event": "convert_to_draft", "created_at": "2026-01-01T12:00:00Z"},
                  {"event": "ready_for_review", "created_at": "2026-01-01T06:00:00Z"}]
        self.assertIn("STALE", self.verdict(self.draft_then_ready(events)))

    def test_ready_time_not_used_with_trigger(self):
        # trigger があれば、基準は最新の trigger の時刻 (ready の event は見ない)
        data = self.draft_then_ready([{"event": "ready_for_review", "created_at": "2026-01-03T00:00:00Z"}], **{
            "repos/o/r/issues/5/comments": [{"id": 1, "body": "@codex review", "created_at": "2026-01-01T06:00:00Z", "user": _ME}],
            "repos/o/r/issues/comments/1/reactions": [_react("+1", "2026-01-03T00:05:00Z")],
        })
        self.assertIn("STALE", self.verdict(data))


if __name__ == "__main__":
    unittest.main()
