"""Grep handler (0.34.0) の床テスト。

判定表は ``docs/MATRIX.md`` の「Grep handler」節と対。設計の根拠と
``tool_input`` の実形は ``handlers/grep_handler.py`` のモジュール docstring。

``glob`` は Bash operand と**同じ三態** (deny / ``ask_or_allow`` / allow)。
**``ask`` を作らないのはディレクトリ走査だけ** — ``path`` がディレクトリ /
未指定のときは allow に倒す。例外経路は ``ask_or_deny`` (``__main__`` の
catch-all と同じ向き)。
"""
from __future__ import annotations

import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from _testutil import FIXTURES  # noqa: F401

from core import output
from handlers import grep_handler
from handlers.grep_handler import handle


def _envelope(tool_input: dict, cwd: str, mode: str = "default") -> dict:
    return {
        "hook_event_name": "PreToolUse",
        "tool_name": "Grep",
        "tool_input": tool_input,
        "cwd": cwd,
        "permission_mode": mode,
    }


def _decision(resp: dict) -> str | None:
    return (resp.get("hookSpecificOutput") or {}).get("permissionDecision")


def _reason(resp: dict) -> str:
    return (resp.get("hookSpecificOutput") or {}).get("permissionDecisionReason") or ""


class BaseGrep(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(lambda: shutil.rmtree(self.tmp, ignore_errors=True))
        self.home = os.path.join(self.tmp, "home")
        self.xdg = os.path.join(self.tmp, "xdg")
        os.makedirs(self.home)
        os.makedirs(self.xdg)
        self._env_patcher = mock.patch.dict(
            os.environ, {"HOME": self.home, "USERPROFILE": self.home, "XDG_CONFIG_HOME": self.xdg}
        )
        self._env_patcher.start()
        self.addCleanup(self._env_patcher.stop)
        (Path(self.tmp) / ".env").write_text("JWT_SECRET=dummy\n")
        (Path(self.tmp) / "README.md").write_text("# hi\n")
        (Path(self.tmp) / "sub").mkdir()
        (Path(self.tmp) / "sub" / ".env").write_text("JWT_SECRET=dummy\n")

    def _grep(self, tool_input: dict, mode: str = "default") -> dict:
        return handle(_envelope(tool_input, self.tmp, mode=mode))


class TestGrepPath(BaseGrep):
    def test_relative_sensitive_file_denies(self):
        for mode in ("default", "acceptEdits", "auto", "dontAsk", "bypassPermissions"):
            with self.subTest(mode=mode):
                r = self._grep({"pattern": "SECRET", "path": ".env"}, mode=mode)
                self.assertEqual(_decision(r), "deny")

    def test_absolute_sensitive_file_denies(self):
        r = self._grep(
            {"pattern": "SECRET", "path": os.path.join(self.tmp, "sub", ".env")}
        )
        self.assertEqual(_decision(r), "deny")

    def test_output_mode_does_not_change_the_verdict(self):
        # files_with_matches でもファイル名は漏れる (既存の非目的の範囲) が、
        # content と同じく deny にする。``output_mode`` は判定に使わない。
        for om in ("content", "files_with_matches", "count", None):
            with self.subTest(output_mode=om):
                ti = {"pattern": "SECRET", "path": ".env"}
                if om is not None:
                    ti["output_mode"] = om
                self.assertEqual(_decision(self._grep(ti)), "deny")

    def test_non_sensitive_file_allows(self):
        r = self._grep({"pattern": "hi", "path": "README.md"})
        self.assertTrue(output.is_allow(r))

    def test_directory_allows(self):
        r = self._grep({"pattern": "SECRET", "path": "sub"})
        self.assertTrue(output.is_allow(r))

    def test_sensitive_named_directory_allows(self):
        """``python -m venv .env`` 等で ``.env`` がディレクトリの構成。

        ディレクトリ走査で配下の行が返る経路は Bash の ``grep -r X .`` と
        同じ既知の限界として allow にする (ここで deny すると venv を置いた
        repo で全検索が止まる)。
        """
        d = Path(self.tmp) / "venv-style"
        (d / ".env").mkdir(parents=True)
        (d / ".env" / "note.txt").write_text("x\n")
        r = self._grep({"pattern": "x", "path": "venv-style/.env"})
        self.assertTrue(output.is_allow(r))

    def test_missing_path_allows(self):
        r = self._grep({"pattern": "SECRET", "path": "nope/.env"})
        self.assertTrue(output.is_allow(r))

    def test_no_path_and_no_glob_allows(self):
        r = self._grep({"pattern": "SECRET"})
        self.assertTrue(output.is_allow(r))

    def test_template_file_allows(self):
        (Path(self.tmp) / ".env.example").write_text("FOO=bar\n")
        r = self._grep({"pattern": "FOO", "path": ".env.example"})
        self.assertTrue(output.is_allow(r))

    def test_suffix_dotenv_denies(self):
        # 0.34.0 の ``*.env`` 追加が Grep でも効く。
        (Path(self.tmp) / "production.env").write_text("SECRET=x\n")
        r = self._grep({"pattern": "SECRET", "path": "production.env"})
        self.assertEqual(_decision(r), "deny")

    def test_symlink_matches_read_handler(self):
        target = Path(self.tmp) / "real.txt"
        target.write_text("JWT_SECRET=dummy\n")
        link = Path(self.tmp) / "link.env"
        os.symlink(target, link)
        self.assertEqual(_decision(self._grep({"pattern": "x", "path": "link.env"})), "ask")
        self.assertEqual(
            _decision(
                self._grep({"pattern": "x", "path": "link.env"}, mode="bypassPermissions")
            ),
            "deny",
        )

    def test_uncertain_path_does_not_hide_a_definite_glob_deny(self):
        """path が不確定 (symlink) でも glob 単独で deny が確定するなら deny (マージ前レビューの指摘)。

        以前は symlink の ask_or_deny で早期 return し ``glob`` を見ていなかったため、
        ``path=link.env, glob=.env`` が ask になり、承認すると OR (最も強い判定) の
        契約が崩れていた。glob が不確定 (`*.py`) なら path の ask はそのまま残る。
        """
        target = Path(self.tmp) / "real.txt"
        target.write_text("JWT_SECRET=dummy\n")
        link = Path(self.tmp) / "link.env"
        os.symlink(target, link)
        self.assertEqual(
            _decision(self._grep({"pattern": "x", "path": "link.env", "glob": ".env"})),
            "deny",
        )
        self.assertEqual(
            _decision(self._grep({"pattern": "x", "path": "link.env", "glob": "*.py"})),
            "ask",
        )

    def test_special_file_matches_read_handler(self):
        """機密名の FIFO は Read handler と同じ ``ask_or_deny`` (0.34.0 P3-7)。

        MATRIX の Grep 表に行があるのに床が無く、``cls == "special"`` 分岐を
        削っても 1 件も落ちなかったため追加した。
        """
        fifo = Path(self.tmp) / "a.secret"
        if not hasattr(os, "mkfifo"):
            self.skipTest("FIFO は POSIX のみ (Windows には名前付きパイプの別体系しか無い)")
        os.mkfifo(fifo)
        self.assertEqual(_decision(self._grep({"pattern": "x", "path": "a.secret"})), "ask")
        self.assertEqual(
            _decision(
                self._grep({"pattern": "x", "path": "a.secret"}, mode="bypassPermissions")
            ),
            "deny",
        )

    def test_lstat_error_matches_read_handler(self):
        """``lstat`` 失敗 (権限 / IO) も ``ask_or_deny`` (0.34.0 P3-7)。"""
        if os.name == "nt":
            self.skipTest("Windows の chmod は読み取り専用属性しか変えず、lstat を失敗させられない")
        locked = Path(self.tmp) / "locked"
        locked.mkdir()
        (locked / "id_rsa").write_text("dummy\n")
        os.chmod(locked, 0o000)
        self.addCleanup(lambda: os.chmod(locked, 0o755))
        if os.geteuid() == 0:  # pragma: no cover — root では権限で弾けない
            self.skipTest("root では chmod 000 でも lstat が通る")
        self.assertEqual(
            _decision(self._grep({"pattern": "x", "path": "locked/id_rsa"})), "ask"
        )

    def test_path_parts_are_evaluated(self):
        """``path`` は Read と同じ ``parts=True`` で評価する (0.34.0 P3-7)。

        ``.env/bin/activate`` は末尾要素が非機密でも途中要素が機密名なので
        deny。Bash operand (``parts=False``) とは意図的に非対称 — Grep の
        ``path`` は Read の ``file_path`` と同じ「実在するパス」だから。
        """
        d = Path(self.tmp) / "venv" / ".env" / "bin"
        d.mkdir(parents=True)
        (d / "activate").write_text("x\n")
        self.assertEqual(
            _decision(self._grep({"pattern": "x", "path": "venv/.env/bin/activate"})),
            "deny",
        )

    def test_npmrc_content_gate_applies(self):
        # Read と同じ内容ゲートを通る (``is_sensitive`` ではなく Read handler の
        # ゲートが判定するのは値の露出経路だから) — Grep は中身を開かないので
        # ここでは **ゲートを通さず** 従来どおり deny する。判定表の非対称を
        # 明示的に固定しておく。
        (Path(self.tmp) / ".npmrc").write_text("engine-strict=true\n")
        r = self._grep({"pattern": "engine", "path": ".npmrc"})
        self.assertEqual(_decision(r), "deny")


# Claude Code が Grep の path から落とす前後の文字 (JavaScript の ``trim`` と同じ
# 集合の全 25 文字: WhiteSpace + LineTerminator)。Python の ``str.strip()`` が
# 落とさない U+FEFF を含む。製品側の定数を import せず、仕様から書き起こす
_CLI_TRIMMED = tuple("\t\n\v\f\r ") + tuple(
    chr(c)
    for c in (0x00A0, 0x1680, *range(0x2000, 0x200B), 0x2028, 0x2029, 0x202F, 0x205F, 0x3000, 0xFEFF)
)
_MODES = ("default", "acceptEdits", "auto", "dontAsk", "bypassPermissions")


class TestGrepPathAsCliExpands(BaseGrep):
    """``path`` は Grep が実際に検索するパスに展開してから判定する (0.36.8)。

    CLI 2.1.334 の実測 (nested の claude を ``--tools Grep`` で起動): Grep の
    ``path`` は、hook にはモデルが書いたままの文字列 (``~/<dir>/keep.pem`` /
    ``" <abs>/notes.txt"`` / ``"<abs>/keep.pem "``) が届き、Grep は ``~`` を
    ホームに展開し前後の空白を落としたパスを検索して一致行を返した。0.36.7 の
    hook は cwd に結合した存在しないパスとして allow していた。Read / Edit /
    Write の ``file_path`` は展開済みの絶対パスで届くので、この食い違いは
    Grep だけ。
    """

    def setUp(self):
        super().setUp()
        proj = Path(self.home) / "proj"
        proj.mkdir()
        (proj / ".env").write_text("JWT_SECRET=dummy\n")
        (proj / "README.md").write_text("# hi\n")
        self.proj = proj

    def _forms(self, rel: str) -> list[str]:
        """``<HOME>/proj/<rel>`` を Grep に検索させる path の書き方 (絶対パス以外)。"""
        absolute = str(self.proj / rel)
        tilde = "~/proj/" + rel
        forms = [tilde, "~//proj/" + rel, " " + tilde, tilde + " ", " " + absolute, absolute + " "]
        forms += [ch + tilde + ch for ch in _CLI_TRIMMED]
        forms += [ch + absolute + ch for ch in _CLI_TRIMMED]
        return forms

    def test_sensitive_file_under_home_denies_in_every_form(self):
        self.assertEqual(len(set(_CLI_TRIMMED)), 25)
        forms = self._forms(".env")
        self.assertEqual(len(forms), 6 + 2 * len(_CLI_TRIMMED))
        for form in forms:
            for mode in _MODES:
                with self.subTest(path=form, mode=mode):
                    r = self._grep({"pattern": "SECRET", "path": form}, mode=mode)
                    self.assertEqual(_decision(r), "deny")

    def test_relative_path_with_surrounding_whitespace_denies(self):
        for ch in _CLI_TRIMMED:
            for form in (ch + ".env", ".env" + ch, ch + "sub/.env" + ch):
                with self.subTest(path=form):
                    r = self._grep({"pattern": "SECRET", "path": form}, mode="auto")
                    self.assertEqual(_decision(r), "deny")

    def test_every_form_gets_the_same_response_as_the_absolute_path(self):
        """展開後に同じパスになる書き方は、絶対パスと同じ応答 (判定と文面) を返す。

        配置の形 (symlink / hard link / ディレクトリ / 無い / 大文字小文字違い) を
        並べ、どれでも書き方で応答が変わらないことを見る。文面まで比べるので、
        deny の ``matched_target`` と除外の案内も展開後の形になる (空白付きの
        まま出すと、案内の basename に空白が残る)。
        """
        os.symlink(self.proj / "README.md", self.proj / "link.env")
        os.link(self.proj / "README.md", self.proj / "hard.env")
        os.link(self.proj / ".env", self.proj / "hardcopy.txt")
        (self.proj / "dir.env").mkdir()
        names = (".env", "README.md", "link.env", "hard.env", "hardcopy.txt",
                 "dir.env", "missing.env", ".ENV")
        seen: set[str | None] = set()
        for name in names:
            absolute = str(self.proj / name)
            for mode in ("default", "auto", "bypassPermissions"):
                expected = self._grep({"pattern": "x", "path": absolute}, mode=mode)
                seen.add(_decision(expected))
                for form in self._forms(name):
                    with self.subTest(name=name, mode=mode, path=form):
                        self.assertEqual(
                            self._grep({"pattern": "x", "path": form}, mode=mode),
                            expected,
                        )
        # 比較が空にならないこと: 絶対パスの側で deny / ask / allow が全部出ている
        self.assertTrue({"deny", "ask"} <= seen, seen)
        self.assertTrue(
            output.is_allow(self._grep({"pattern": "x", "path": str(self.proj / "README.md")}))
        )

    def test_home_reached_through_a_symlink(self):
        """HOME が symlink (親ディレクトリの symlink) でも、展開後のパスで判定する。"""
        link_home = os.path.join(self.tmp, "home-link")
        os.symlink(self.home, link_home, target_is_directory=True)
        with mock.patch.dict(os.environ, {"HOME": link_home, "USERPROFILE": link_home}):
            for form in ("~/proj/.env", " ~/proj/.env\t"):
                with self.subTest(path=form):
                    r = self._grep({"pattern": "SECRET", "path": form}, mode="auto")
                    self.assertEqual(_decision(r), "deny")

    def test_tilde_user_is_not_expanded(self):
        """``~<user>/`` は CLI と同じく展開しない (cwd 相対の ``~<user>`` ディレクトリ)。

        ``os.path.expanduser`` を丸ごと通すと、ここは実在するユーザーのホームに
        展開され、cwd の下の ``~<user>/proj/.env`` を検索する Grep と食い違う。
        """
        import getpass

        user = getpass.getuser()
        literal = Path(self.tmp) / ("~" + user) / "proj"
        literal.mkdir(parents=True)
        (literal / ".env").write_text("JWT_SECRET=dummy\n")
        r = self._grep({"pattern": "SECRET", "path": "~" + user + "/proj/.env"}, mode="auto")
        self.assertEqual(_decision(r), "deny")

    def test_whitespace_only_path_is_the_cwd(self):
        # CLI は空になった path を cwd として検索する (ディレクトリ走査 = allow)。
        # glob は従来どおり判定する
        for form in ("   ", "\t\n", "\ufeff"):
            with self.subTest(path=form):
                self.assertTrue(output.is_allow(self._grep({"pattern": "x", "path": form})))
                r = self._grep({"pattern": "x", "path": form, "glob": ".env"})
                self.assertEqual(_decision(r), "deny")

    def test_tilde_alone_is_the_home_directory(self):
        for form in ("~", " ~ ", "~/"):
            with self.subTest(path=form):
                self.assertTrue(output.is_allow(self._grep({"pattern": "x", "path": form})))

    def test_deny_reason_shows_the_expanded_path(self):
        reason = _reason(self._grep({"pattern": "SECRET", "path": " .env "}))
        lines = reason.split("\n")
        self.assertIn("matched_target: .env", lines)
        reason = _reason(self._grep({"pattern": "SECRET", "path": "~/proj/.env"}))
        self.assertIn("matched_target: " + str(self.proj / ".env"), reason.split("\n"))

    def _grep_without_home(self, state: str, raw: str) -> dict:
        """``HOME`` を空 (``"empty"``) か未設定 (``"unset"``) にして Grep を判定する。"""
        env = {k: v for k, v in os.environ.items() if k != "HOME"}
        if state == "empty":
            env["HOME"] = ""
        with mock.patch.dict(os.environ, env, clear=True):
            try:
                return self._grep({"pattern": "SECRET", "path": raw}, mode="auto")
            except Exception as e:  # noqa: BLE001 - 変異で漏れた例外は FAIL に数える
                self.fail(f"handle raised {type(e).__name__}: {e}")

    @unittest.skipIf(os.name == "nt", "passwd のホームは POSIX だけ")
    def test_empty_or_unset_home_searches_under_the_password_entry(self):
        """``HOME`` が空・未設定でも、CLI と同じく passwd のホームの下で判定する。

        CLI (Bun の ``os.homedir()``) は空の ``HOME`` でも passwd のホームを返す
        (Bun 1.3.13 実測)。Python の ``expanduser`` は空の ``HOME`` で ``/`` を
        返すので、そのままだと ``/proj/.env`` (無い) として allow していた。
        passwd は偽の値に差し替え、tmp の下のホームを指させる。
        """
        from types import SimpleNamespace

        entry = SimpleNamespace(pw_dir=self.home)
        for state in ("empty", "unset"):
            with self.subTest(home=state), mock.patch("pwd.getpwuid", return_value=entry):
                self.assertEqual(_decision(self._grep_without_home(state, "~/proj/.env")), "deny")

    @unittest.skipIf(os.name == "nt", "passwd のホームは POSIX だけ")
    def test_undeterminable_home_keeps_the_literal_tilde_directory(self):
        """ホームを決められないときは展開せず、0.36.7 と同じ cwd 相対の ``~`` で判定する。

        ``HOME`` が空で passwd も引けないときに ``/`` へ展開すると、cwd の ``~``
        ディレクトリの下で 0.36.7 が止めていたファイルを allow に変える。
        """
        literal = Path(self.tmp) / "~" / "x"
        literal.mkdir(parents=True)
        (literal / ".env").write_text("JWT_SECRET=dummy\n")
        with mock.patch("pwd.getpwuid", side_effect=KeyError("uid")):
            self.assertEqual(_decision(self._grep_without_home("empty", "~/x/.env")), "deny")

    def test_nfc_is_not_applied_so_an_nfd_root_keeps_path_rules(self):
        """CLI が最後にかける NFC は写さない (``expand_like_cli`` の docstring の判断を固定する)。

        project root が NFD の名前 (macOS の Finder で作った濁点入りの名前など) で、
        path 形 rule が ``config/master.yml`` だけのとき、``~/<NFD の名前>/...`` は
        絶対パスと同じく deny する。展開後のパスだけを NFC にすると、NFD の root
        との文字列比較が外れて allow に落ちる。
        """
        import unicodedata

        name = unicodedata.normalize("NFD", "がくしゅう")
        self.assertNotEqual(name, unicodedata.normalize("NFC", name))
        root = Path(self.home) / name
        (root / ".git").mkdir(parents=True)
        (root / "config").mkdir()
        (root / "config" / "master.yml").write_text("k: v\n")
        local = Path(self.home) / ".claude" / "sensitive-files-guardrail"
        local.mkdir(parents=True)
        (local / "patterns.local.txt").write_text("config/master.yml\n")
        with mock.patch.dict(os.environ, {"CLAUDE_PROJECT_DIR": str(root)}):
            absolute = handle(_envelope(
                {"pattern": "k", "path": str(root / "config" / "master.yml")}, str(root)
            ))
            tilde = handle(_envelope(
                {"pattern": "k", "path": "~/" + name + "/config/master.yml"}, str(root)
            ))
        self.assertEqual(_decision(absolute), "deny")
        self.assertEqual(_decision(tilde), "deny")


@unittest.skipUnless(os.name == "nt", "Git Bash の表記を読み替えるのは Windows の Claude Code だけ")
class TestGrepPathGitBashDriveOnWindows(BaseGrep):
    """Windows では Git Bash の表記 ``/c/...`` の path を ``C:\\...`` と同じに判定する (0.36.11)。

    CLI 2.1.334 の本体の読み: Windows の Grep は path が ``/`` + 英字 1 文字 + ``/`` で
    始まると ``C:\\...`` に読み替えて検索する。0.36.10 までの hook は読み替えず、存在
    しないパスとして allow していた。macOS / Linux の CLI は読み替えないので、文字列の
    変換は ``test_safepath.TestExpandLikeCliGitBashDrive`` がどの OS でも見て、この
    クラスは Windows でだけ走る。
    """

    def setUp(self):
        super().setUp()
        proj = Path(self.tmp) / "proj"
        proj.mkdir()
        (proj / ".env").write_text("JWT_SECRET=dummy\n")
        (proj / "README.md").write_text("# hi\n")
        self.proj = proj

    def _drive_path(self, name: str) -> str:
        """``<tmp>/proj/<name>`` をドライブ文字 (大文字) で始まる絶対パスで書いた形。"""
        drive, rest = os.path.splitdrive(str(self.proj / name))
        if len(drive) != 2 or drive[1] != ":" or not rest.startswith("\\"):
            self.skipTest("tmp がドライブ文字で始まらない: " + str(self.proj))
        return drive.upper() + rest

    def _git_bash_forms(self, drive_path: str) -> list[str]:
        """同じファイルを Git Bash の表記で書いた形。CLI はどれも ``drive_path`` に読み替える。"""
        letter, rest = drive_path[0], drive_path[2:]
        slashed = rest.replace("\\", "/")
        return [
            "/" + letter.lower() + slashed,
            "/" + letter.upper() + slashed,
            " /" + letter.lower() + slashed + "\t",
            "/" + letter.lower() + "/" + rest[1:],  # 先頭の後ろは ``\`` 区切りのまま
        ]

    def test_sensitive_file_denies_in_every_mode(self):
        forms = self._git_bash_forms(self._drive_path(".env"))
        self.assertEqual(len(forms), 4)
        for form in forms:
            for mode in _MODES:
                with self.subTest(path=form, mode=mode):
                    r = self._grep({"pattern": "SECRET", "path": form}, mode=mode)
                    self.assertEqual(_decision(r), "deny")

    def test_every_form_gets_the_same_response_as_the_drive_path(self):
        """配置の形 (symlink / hard link / ディレクトリ / 無い / 大文字小文字違い) ごとに、
        Git Bash の表記がドライブ文字の絶対パスと同じ応答 (判定と文面) を返す。"""
        os.symlink(self.proj / "README.md", self.proj / "link.env")
        os.link(self.proj / "README.md", self.proj / "hard.env")
        os.link(self.proj / ".env", self.proj / "hardcopy.txt")
        (self.proj / "dir.env").mkdir()
        names = (".env", "README.md", "link.env", "hard.env", "hardcopy.txt",
                 "dir.env", "missing.env", ".ENV")
        seen: set[str | None] = set()
        for name in names:
            drive_path = self._drive_path(name)
            for mode in ("default", "auto", "bypassPermissions"):
                expected = self._grep({"pattern": "x", "path": drive_path}, mode=mode)
                seen.add(_decision(expected))
                for form in self._git_bash_forms(drive_path):
                    with self.subTest(name=name, mode=mode, path=form):
                        self.assertEqual(
                            self._grep({"pattern": "x", "path": form}, mode=mode),
                            expected,
                        )
        # 比較が空にならないこと: ドライブ文字の側で deny / ask / allow が全部出ている
        self.assertTrue({"deny", "ask"} <= seen, seen)
        self.assertTrue(
            output.is_allow(self._grep({"pattern": "x", "path": self._drive_path("README.md")}))
        )


class TestGrepGlob(BaseGrep):
    def test_literal_sensitive_glob_denies(self):
        for glob in (".env", ".npmrc", "id_rsa"):
            with self.subTest(glob=glob):
                r = self._grep({"pattern": "x", "glob": glob})
                self.assertEqual(_decision(r), "deny")

    def test_dotenv_expanding_glob_denies(self):
        # Bash operand と同じ規則 (``_glob_operand_is_dotenv_match``)。
        for glob in (".env*", "**/.env", "*/.env", ".en?"):
            with self.subTest(glob=glob):
                r = self._grep({"pattern": "x", "glob": glob})
                self.assertEqual(_decision(r), "deny")

    def test_literal_glob_honors_user_exclusion(self):
        """利用者の ``!.env`` (last-match-wins の除外) は literal glob にも効く (マージ前レビューの指摘)。

        以前は dotenv stem の展開判定を literal にも当てていたため、rules を見ずに
        deny していた。wildcard 分岐 (``.env*``) は従来どおり deny のまま。
        """
        local = Path(self.home) / ".claude" / "sensitive-files-guardrail"
        local.mkdir(parents=True)
        (local / "patterns.local.txt").write_text("!.env\n")
        self.assertEqual(_decision(self._grep({"pattern": "x", "glob": ".env"})), None)
        self.assertEqual(_decision(self._grep({"pattern": "x", "glob": ".env*"})), "deny")
        self.assertEqual(_decision(self._grep({"pattern": "x", "glob": ".npmrc"})), "deny")

    def test_non_sensitive_literal_glob_allows(self):
        # ワイルドカードを含まない literal だけが allow に落ちる。
        for glob in ("README.md", "src/main.py", "Makefile"):
            with self.subTest(glob=glob):
                r = self._grep({"pattern": "x", "glob": glob})
                self.assertTrue(output.is_allow(r))

    def test_wildcard_glob_is_ask_or_allow(self):
        """0.34.0 (マージ前レビュー P2-3): wildcard glob は Bash と同じ三態。

        0.34.0 の初版は「``ask`` は作らない」方針でこれらを全部 allow に
        していたが、同じ意図の Bash operand (``grep x *.pem``) が
        ``ask_or_allow`` なので **Grep の方が緩い**状態だった。Bash の
        ``glob_uncertain`` をそのまま再利用して揃える (ユーザー判定)。

        ``*.py`` / ``*.log`` のような無害な glob も ask 側に入る — Bash の
        positional operand と同じ扱いに倒したため (``--include='*.py'`` 形は
        Bash では allow だが、揃え先は positional 側)。
        """
        # ``*`` / ``src/**`` は絞り込みではなく走査そのもの (ディレクトリ走査と同じ扱い)
        for glob in ("*.py", "**/*.ts", "src/**", "*", "**", "*.log", "*.pem", "id_rsa*"):
            with self.subTest(glob=glob):
                self.assertEqual(_decision(self._grep({"pattern": "x", "glob": glob})), "ask")
                for mode in ("auto", "bypassPermissions"):
                    self.assertTrue(
                        output.is_allow(
                            self._grep({"pattern": "x", "glob": glob}, mode=mode)
                        ),
                        msg=f"{glob} in {mode}",
                    )

    def test_dot_matching_wildcards_deny_under_ripgrep_semantics(self):
        """``*.env`` は Grep では **deny** (Bash operand とは意味論が違う。マージ前レビューの指摘)。

        Bash の ``cat *.env`` は shell の pathname expansion で先頭ドットの
        ``.env`` に展開されないので ask / allow だが、Grep の glob は ripgrep
        (gitignore 流) が解釈し先頭ドットを特別扱いしない — ``rg -g '*.env'``
        は ``.env`` を検索する。同様に ``*`` / ``[.]env`` / ``?env`` / ``*env`` も deny。
        """
        for glob in ("*.env", "[.]env", "?env", "*env", "*.envrc", "sub/*.env", "**/[.]env"):
            with self.subTest(glob=glob):
                r = self._grep({"pattern": "x", "glob": glob})
                self.assertEqual(_decision(r), "deny")
                r = self._grep({"pattern": "x", "glob": glob}, mode="auto")
                self.assertEqual(_decision(r), "deny", "autonomous でも deny")

    def test_glob_is_checked_even_when_path_is_a_directory(self):
        r = self._grep({"pattern": "x", "path": "sub", "glob": ".env"})
        self.assertEqual(_decision(r), "deny")

    def test_directory_path_with_wildcard_glob_is_ask_or_allow(self):
        r = self._grep({"pattern": "x", "path": "sub", "glob": "*.py"})
        self.assertEqual(_decision(r), "ask")

    def test_directory_path_without_glob_allows(self):
        """ディレクトリ走査だけは ``ask`` を作らない (既知の限界のまま)。"""
        r = self._grep({"pattern": "x", "path": "sub"})
        self.assertTrue(output.is_allow(r))

    def test_lenient_note_is_gated_like_bash(self):
        """lenient allow の開示 note は Bash と同じ絞りを通す (0.33.0 の契約)。

        ``core/output.py``: 「この関数を別 tool から呼ぶときは同じ絞りを通すか、
        頻度が問題にならないことを確認すること」。機密パターンらしい glob
        (``*.pem``) には載り、日常 glob (``*.py``) には載らない。
        """
        with_note = self._grep({"pattern": "x", "glob": "*.pem"}, mode="auto")
        self.assertTrue(output.is_allow(with_note))
        self.assertTrue(output.additional_context_of(with_note))
        without = self._grep({"pattern": "x", "glob": "*.py"}, mode="auto")
        self.assertTrue(output.is_allow(without))
        self.assertFalse(output.additional_context_of(without))


class TestGrepGlobBraces(BaseGrep):
    """ブレース展開 (0.34.0 のマージ前レビュー P2-2)。

    Claude Code の ``glob`` は ``"*.{ts,tsx}"`` を解釈する。Bash 側には同等の
    扱いが無い (``{`` は hard-stop として ask に倒れるだけ) ので、Grep 側に
    だけ「分岐ごとに判定して最も強い結論を採る」を足した。
    """

    # (ラベル = 畳む前のテスト名, glob, 期待する判定)。畳む前に glob を並べて
    # ループしていたテストは、同じラベルの行を並べてある
    BRACE_CASES = (
        ("test_brace_branch_with_dotenv_denies", "{.env,x}", "deny"),
        ("test_brace_branch_with_dotenv_denies", "{.env,*.py}", "deny"),
        ("test_brace_branch_with_dotenv_denies", "**/{.env,a}", "deny"),
        ("test_brace_branch_with_dotenv_denies", "{.env*,src}", "deny"),
        ("test_brace_branch_with_literal_sensitive_name_denies", "{id_rsa,notes.txt}", "deny"),
        # ``.en{v,x}`` → ``.env`` / ``.enx``。分岐の 1 つが dotenv stem。
        ("test_brace_suffix_expansion_denies", ".en{v,x}", "deny"),
        ("test_harmless_brace_glob_is_ask_or_allow", "*.{ts,tsx}", "ask"),
        ("test_harmless_brace_glob_is_ask_or_allow", "{src,lib}/**", "ask"),
        # 分岐が全部 literal 非機密でも ``{`` はワイルドカードなので ask。
        # Bash は ``{`` を hard-stop として ask に倒す (``cat {a,b}`` = ask)
        # ので、結論は Bash と揃う。
        ("test_literal_only_brace_glob_is_ask", "{a,b}", "ask"),
        # 展開できない形は「判定できない wildcard」として ask 側に落とす。
        ("test_unterminated_or_oversized_brace_is_ask_not_allow", "{.env,x", "ask"),
        ("test_unterminated_or_oversized_brace_is_ask_not_allow", "a{b{c,d}", "ask"),
        ("test_unterminated_or_oversized_brace_is_ask_not_allow", "{a,b}" * 9, "ask"),
    )

    def test_brace_globs(self):
        self.assertTrue(self.BRACE_CASES)
        for case, glob, expected in self.BRACE_CASES:
            with self.subTest(case=case, glob=glob):
                self.assertEqual(
                    _decision(self._grep({"pattern": "x", "glob": glob})), expected
                )


class TestGrepGlobSplitLikeCli(BaseGrep):
    """``glob`` を Claude Code と同じく片に分けてから判定する (0.36.9)。

    Claude Code (2.1.334) の Grep は ``glob`` を空白で分け、``{`` と ``}`` を含む片は
    波括弧の外のカンマで、それ以外の片はカンマで分けて、片ごとに ``--glob`` を
    ripgrep に渡す。``"*.txt,.env"`` / ``".env "`` は ``--glob .env`` を含むので、
    gitignore 済みの ``.env`` も検索される (明示した ``--glob`` は ``.gitignore`` を
    上書きする。nested の claude で実測)。0.36.8 までは文字列全体を 1 つの glob と
    読み、``.env`` の一致行を auto で返していた。
    """

    # (glob, POSIX の片, Windows の片 (None は POSIX と同じ))。期待値は CLI 2.1.334 の
    # 本体の分割処理をそのまま JavaScript で走らせた出力 (全 code point の
    # 空白の集合と 5 万件の glob で、この実装と一致することも確かめた)
    SPLIT_CASES = (
        ("*.txt,.env", ["*.txt", ".env"], None),
        ("*.py .env", ["*.py", ".env"], None),
        ("*.py, .env", ["*.py", ".env"], None),
        (".env ", [".env"], None),
        (" .env", [".env"], None),
        (".env\t", [".env"], None),
        (".env\u3000", [".env"], None),
        ("\ufeff.env", [".env"], None),
        (".env\u2028x", [".env", "x"], None),
        # JavaScript の ``\s`` に入らない (Python の ``\s`` には入る) ので分けない
        (".env\x85", [".env\x85"], None),
        ("\x1c.env", ["\x1c.env"], None),
        (".env,", [".env"], None),
        (",.env", [".env"], None),
        ("a,,b", ["a", "b"], None),
        (" , ", [], None),
        # 波括弧の中のカンマでは分けない
        ("*.{py,env},.env", ["*.{py,env}", ".env"], None),
        ("{a,b},{c,d}", ["{a,b}", "{c,d}"], None),
        ("*.py,{.e,x}nv", ["*.py", "{.e,x}nv"], None),
        ("a{b{c,d}", ["a{b{c,d}"], None),
        ("{{a}b,c},d", ["{{a}b,c}", "d"], None),
        # ``{`` と ``}`` の片方だけの片は、波括弧もエスケープも数えずにカンマで分ける
        ("{.env,x", ["{.env", "x"], None),
        ("a\\,b}", ["a\\", "b}"], None),
        # 深さは 0 より下がらない
        ("}{,.env", ["}{,.env"], None),
        ("{a,b}},c", ["{a,b}}", "c"], None),
        # エスケープ: POSIX はバックスラッシュと次の 1 文字、Windows は ``\,`` だけ
        ("\\{.env,x\\}", ["\\{.env", "x\\}"], ["\\{.env,x\\}"]),
        ("{a,b}\\,c", ["{a,b}\\,c"], None),
        # ``[...]`` の中のカンマは数えない (波括弧を含む片だけ)
        ("[,],.env", ["[", "]", ".env"], None),
        ("{[,],x},.env", ["{[,],x}", ".env"], None),
        ("[,]{a,b},c", ["[,]{a,b}", "c"], None),
        ("[],]{a,b},c", ["[],]{a,b}", "c"], None),
        ("[!],]{a,b},c", ["[!],]{a,b}", "c"], None),
        ("[^],]{a,b},c", ["[^],]{a,b}", "c"], None),
        ("[{]a,b", ["[{]a", "b"], None),
    )

    def test_split_matches_the_cli(self):
        self.assertTrue(self.SPLIT_CASES)
        for glob, posix, windows in self.SPLIT_CASES:
            with self.subTest(glob=glob):
                self.assertEqual(grep_handler._split_like_cli(glob, windows=False), posix)
                self.assertEqual(
                    grep_handler._split_like_cli(glob, windows=True),
                    posix if windows is None else windows,
                )

    def test_space_set_is_the_javascript_one(self):
        """区切りの空白は JavaScript の ``\\s`` (= ``trim`` の 25 文字) だけ。

        集合そのものは ``core.safepath._JS_TRIM_CHARS`` (``test_safepath`` が固定)。
        Python の ``\\s`` だけにある文字 (U+001C〜U+001F・U+0085) と、どちらにも無い
        U+200B / U+180E では分けない。
        """
        from core.safepath import _JS_TRIM_CHARS

        self.assertEqual(len(_JS_TRIM_CHARS), 25)
        for ch in _JS_TRIM_CHARS:
            with self.subTest(ch=hex(ord(ch))):
                self.assertEqual(grep_handler._split_like_cli("a" + ch + "b"), ["a", "b"])
        for ch in "\x1c\x1d\x1e\x1f\x85\u200b\u180e":
            with self.subTest(ch=hex(ord(ch))):
                self.assertEqual(grep_handler._split_like_cli("a" + ch + "b"), ["a" + ch + "b"])

    def test_platform_default(self):
        glob = "\\{.env,x\\}"
        self.assertEqual(
            grep_handler._split_like_cli(glob),
            grep_handler._split_like_cli(glob, windows=os.name == "nt"),
        )

    # (glob, 同じ応答になるはずの 1 片の glob)
    SAME_AS_ONE_PIECE = (
        ("*.txt,.env", ".env"),
        ("*.py .env", ".env"),
        ("*.py\t.env", ".env"),
        ("*.py, .env", ".env"),
        (".env ", ".env"),
        (" .env", ".env"),
        (".env\t", ".env"),
        (".env\u3000", ".env"),
        ("\ufeff.env", ".env"),
        (".env,", ".env"),
        (",.env", ".env"),
        ("*.{txt,py},.env", ".env"),
        (".env,{a,b}", ".env"),
        (".npmrc,", ".npmrc"),
        (" .npmrc", ".npmrc"),
        ("a.txt,.npmrc", ".npmrc"),
        ("server.pem ", "server.pem"),
        ("id_rsa ", "id_rsa"),
        ("*.txt,*.env", "*.env"),
        ("*.py,{.e,x}nv", "{.e,x}nv"),
        ("{.env,x},*.py", "{.env,x}"),
    )

    def test_pieces_get_the_response_of_the_piece_alone(self):
        """DoD: ``*.txt,.env`` / ``*.py .env`` が ``.env`` 単独と同じ判定・同じ文面になる。

        0.36.8 では ``*.txt,.env`` / ``*.py .env`` が ask (auto で allow)、``.env `` /
        ``.npmrc,`` などが全 mode で allow だった。deny の文面と除外の案内は、当たった
        片を名指す (文字列全体だと ``!*.txt,.env`` という効かない除外を案内する)。
        """
        self.assertTrue(self.SAME_AS_ONE_PIECE)
        for glob, piece in self.SAME_AS_ONE_PIECE:
            for mode in ("default", "auto", "bypassPermissions"):
                with self.subTest(glob=glob, mode=mode):
                    alone = self._grep({"pattern": "x", "glob": piece}, mode=mode)
                    self.assertEqual(_decision(alone), "deny")
                    self.assertEqual(
                        self._grep({"pattern": "x", "glob": glob}, mode=mode), alone
                    )

    def test_pieces_that_are_not_separators_stay_whole(self):
        """CLI が分けない文字 (U+0085) では分けない。``.env\\x85`` は ``.env`` ではない。"""
        self.assertTrue(output.is_allow(self._grep({"pattern": "x", "glob": ".env\x85"})))

    def test_harmless_pieces_keep_the_three_states(self):
        for glob, expected in (
            ("*.py,*.ts", "ask"),
            ("*.py .ts", "ask"),
            ("README.md,a.txt", None),
            ("README.md a.txt", None),
            (" , ", None),
        ):
            with self.subTest(glob=glob):
                self.assertEqual(_decision(self._grep({"pattern": "x", "glob": glob})), expected)

    def test_whole_string_deny_is_kept(self):
        """0.36.8 までの読み (文字列全体を 1 つの glob) の deny は外さない。

        ``credentials,a.json`` は CLI の片 (``credentials`` / ``a.json``) では
        ``credentials*.json`` に当たらないが、全体では当たる。旧版の deny を
        allow に変えないために、全体の読みも和に入れる (旧 deny → 新 allow を 0 件)。
        """
        r = self._grep({"pattern": "x", "glob": "credentials,a.json"}, mode="auto")
        self.assertEqual(_decision(r), "deny")
        self.assertIn("matched_target: credentials,a.json", _reason(r))

    def test_exclusion_pieces_do_not_deny(self):
        """``!`` で始まる片は ripgrep の除外で、検索対象を足さない (片としては判定しない)。

        文字列全体の読みの deny も、除外の片だけで当たったものは外す (0.36.12。
        ``!.env`` 単独と ``a.txt,!.env`` は 0.36.11 まで deny。``TestGrepGlobExclusionsOnly``)。
        """
        for glob, expected in (
            ("*.py,!.env", "ask"),
            ("*.py !.env", "ask"),
            ("*,!.env", "ask"),
            ("a.txt,!*.py", "ask"),
            ("README.md,!.env ", None),
            ("!.env", None),
            ("a.txt,!.env", None),
            ("!.env,.env", "deny"),
            (".env,!.env", "deny"),
            # 除外の片が単独では機密名でなく、連結でだけ当たる形は 0.36.11 と同じ deny
            ("credentials,!x.json", "deny"),
            # 先頭でない ``!`` (文字クラスの否定) は除外ではないので、片として判定する
            ("*.py,.e[!x]v", "deny"),
        ):
            with self.subTest(glob=glob):
                self.assertEqual(_decision(self._grep({"pattern": "x", "glob": glob})), expected)

    def test_uncertain_path_with_a_split_glob(self):
        """path が symlink (ask) でも、glob の片が当たれば ``.env`` 単独と同じ deny。"""
        os.symlink(".env", os.path.join(self.tmp, "link.env"))
        alone = self._grep({"pattern": "x", "path": "link.env", "glob": ".env"})
        self.assertEqual(_decision(alone), "deny")
        self.assertEqual(
            self._grep({"pattern": "x", "path": "link.env", "glob": "*.txt,.env"}), alone
        )
        self.assertEqual(
            _decision(self._grep({"pattern": "x", "path": "link.env", "glob": "*.py,*.ts"})),
            "ask",
        )

    def test_lenient_note_sees_the_pieces(self):
        """開示 note の絞りは空白でしか分けないので、全体で載らなければ片を並べて絞り直す。

        ``*.pem,*.py`` には ``*.pem`` と同じく載る (0.36.8 は文字列全体が ``*.pem`` に
        当たらないので載せなかった)。文字列全体でだけ当たる形 (``credentials*,x.json``
        が ``credentials*.json`` に当たる) も 0.36.8 と同じく載る。
        """
        for glob in ("*.pem,*.py", "*.pem", "credentials*,x.json"):
            with self.subTest(glob=glob):
                r = self._grep({"pattern": "x", "glob": glob}, mode="auto")
                self.assertTrue(output.is_allow(r))
                self.assertTrue(output.additional_context_of(r))
        r = self._grep({"pattern": "x", "glob": "*.py,*.ts"}, mode="auto")
        self.assertTrue(output.is_allow(r))
        self.assertFalse(output.additional_context_of(r))

    def test_lenient_note_of_the_whole_string_is_kept(self):
        """0.36.8 で note が載った glob は、片を並べても載ったまま。

        全体と片を 1 本に並べると、64 KiB を超えて絞りが長さで落ちる形と、最後の片が
        ``\\`` で終わり shlex が落ちる形がある。
        """
        for glob in ("*.pem " + "a" * 33000, "*.pem\\ "):
            with self.subTest(glob=glob[:12]):
                r = self._grep({"pattern": "x", "glob": glob}, mode="auto")
                self.assertTrue(output.is_allow(r))
                self.assertTrue(output.additional_context_of(r))


class TestGrepGlobExclusionsOnly(BaseGrep):
    """除外の片だけで当たる、文字列全体の読みの deny を外す (0.36.12)。

    ripgrep の ``--glob '!x'`` は x を検索から外す指定で、検索対象を足さない。0.36.11 までは
    文字列全体を 1 つの名前として読む判定 (0.36.8 の読みの名残り) が ``!.env`` を ``*.env``
    に当たる名前と読み、全 mode で deny にしていた (除外の案内も ``!!.env`` を勧めていた)。
    全体の読みが deny で、片が全部除外のとき、または除外の片だけで当たるとき (除外の片の
    どれかが単独で当たり、除外の片だけを残した文字列でも当たる) は、除外の片を除いた文字列で
    読み直し、空なら名前として判定しない。それ以外の deny は 0.36.11 と同じ。
    """

    # (glob, (除外の片を除いた文字列, 除外の片だけを残した文字列))。``None`` は除外の片が無い
    EXCLUSION_PARTS = (
        ("a.txt", None),
        (" a.txt , b ", None),
        ("{a,!b}", None),
        ("a!b", None),
        ("!.env", ("", "!.env")),
        (" !.env ", ("", "!.env")),
        ("!.env,!x.pem", ("", "!.env,!x.pem")),
        ("a.txt,!.env", ("a.txt", "!.env")),
        ("!.env,a.txt", ("a.txt", "!.env")),
        ("a,!x,b", ("a,b", "!x")),
        ("a !x, b", ("a, b", "!x")),
        (" !x , a ", ("a", "!x")),
        ("credentials !x a.json", ("credentials a.json", "!x")),
        ("a　!x", ("a", "!x")),
        ("{a,!b},!c", ("{a,!b}", "!c")),
        ("a,!x b !y,c", ("a b,c", "!x !y")),
        # 前の片の終わりから探す (``aa`` の中の ``a`` を次の片と取り違えない)
        ("aa,!a,a", ("aa,a", "!a")),
        ("!a,aa,a", ("aa,a", "!a")),
        ("!a,!aa,a", ("a", "!a,!aa")),
    )

    def test_exclusion_parts(self):
        self.assertTrue(self.EXCLUSION_PARTS)
        for glob, expected in self.EXCLUSION_PARTS:
            with self.subTest(glob=glob):
                pieces = grep_handler._split_like_cli(glob, windows=False)
                self.assertEqual(grep_handler._exclusion_parts(glob, pieces), expected)

    @unittest.skipIf(os.name == "nt", "POSIX の分け方 (``\\{`` をエスケープと読む)")
    def test_reread_splits_like_the_piece_loop(self):
        """読み直しは片の判定と同じ分け方を使う。

        POSIX では ``a\\{b,!.env,c}`` の ``\\{`` はエスケープで、片は ``a\\{b`` /
        ``!.env`` / ``c}`` (除外の片 ``!.env`` が単独で機密名)。読み直すと
        ``a\\{b,c}`` で ask。Windows の分け方 (``\\,`` だけを 1 組と読む) では 1 片で
        除外の片が無いので、それで読み直しを決めると全体の読み (``a\\!.env`` が
        ``*.env`` に当たる) の deny が残る。
        """
        glob = "a\\{b,!.env,c}"
        self.assertEqual(
            grep_handler._split_like_cli(glob, windows=False), ["a\\{b", "!.env", "c}"]
        )
        self.assertEqual(grep_handler._split_like_cli(glob, windows=True), [glob])
        self.assertEqual(_decision(self._grep({"pattern": "x", "glob": glob})), "ask")

    # (glob, default の判定)。0.36.11 まではどれも全 mode で deny。片が全部除外か、
    # 除外の片のどれかが単独で機密名に当たる
    LOOSENED = (
        ("!.env", None),
        ("a.txt,!.env", None),
        (" !.env", None),
        ("!.env ", None),
        ("a.txt !.env", None),
        ("!.env,!x.pem", None),
        ("!**/.env", None),
        ("!sub/.env", None),
        ("a.txt,!sub/.env", None),
        ("!x.pem", None),
        ("!!.env", None),
        ("!{.env,a}", None),
        ("!x.secret,a", None),
        ("rsa !x.key", None),
        # 除外の片が 2 つ以上で、単独で当たるのがそのうちの 1 つだけでも読み直す (any)。
        # 先頭の除外の片 (``!node_modules``) は単独では当たらない
        ("a.txt,!node_modules,!.env", None),
        ("*.py,!node_modules,!sub/.env", "ask"),
        # 片が全部除外なら、除外の片だけの文字列が当たらなくても名前として判定しない
        # (末尾の区切りで ``!*.example`` の除外が外れ、全体は ``*.secret*`` に当たる)
        ("!x.secret,!a.example,", None),
        # 残りの片が ask の形は ask (auto で allow)。``*.py`` 単独と同じ
        ("*.py,!sub/.env", "ask"),
    )

    def test_exclusion_only_matches_are_not_judged_as_names(self):
        """DoD: ``!.env`` 単独と ``a.txt,!.env`` が deny にならない。

        rg 16.0.0 の実測で、``--glob '!.env'`` と ``--glob a.txt --glob '!.env'`` は
        ``.env`` を返さない (``--hidden`` の有無・``.gitignore`` の有無の 4 通り)。
        """
        self.assertTrue(self.LOOSENED)
        for glob, default in self.LOOSENED:
            with self.subTest(glob=glob):
                self.assertEqual(_decision(self._grep({"pattern": "x", "glob": glob})), default)
                for mode in ("auto", "bypassPermissions"):
                    self.assertTrue(
                        output.is_allow(self._grep({"pattern": "x", "glob": glob}, mode=mode))
                    )

    def test_globs_of_exclusions_only_never_deny(self):
        """片が全部除外の glob は、どの組み合わせでも deny にならない。"""
        excl = ("!.env", "!*.env", "!.env*", "!**/.env", "!x.pem", "!id_rsa", "!.npmrc",
                "!credentials.json", "!x.secret", "!*", "!", "!!.env", "!{.env,a}", "!\\.env")
        seps = (",", " ", ", ", ",,", "　")
        globs = list(excl)
        globs += [a + sep + b for a in excl for b in excl for sep in seps]
        for glob in globs:
            with self.subTest(glob=glob):
                self.assertNotEqual(
                    _decision(self._grep({"pattern": "x", "glob": glob}, mode="bypassPermissions")),
                    "deny",
                )

    def test_rule_matching_everything_does_not_judge_the_empty_rest(self):
        """除外の片を除くと空になる glob は、利用者の rule が何でも名前として判定しない。

        空の文字列を判定に掛けると、``*`` のような rule が当たって deny に倒れる。
        """
        local = Path(self.home) / ".claude" / "sensitive-files-guardrail"
        local.mkdir(parents=True)
        (local / "patterns.local.txt").write_text("*\n")
        self.assertEqual(_decision(self._grep({"pattern": "x", "glob": "README.md"})), "deny")
        for glob in ("!.env", " !x , !y "):
            with self.subTest(glob=glob):
                self.assertTrue(output.is_allow(self._grep({"pattern": "x", "glob": glob})))

    # (glob, deny の文面が名指す形)。除外の片だけで当たる形でも、除外の片を除いた全体の
    # 読みが当たるなら deny のまま (文面は除いた後の形)
    KEPT = (
        ("credentials,!x.pem,a.json", "credentials,a.json"),
        ("credentials !x.key a.json", "credentials a.json"),
        ("!x.secret,credentials,a.json", "credentials,a.json"),
        # 片が当たる形は 0.36.11 と同じ
        ("!.env,.env", ".env"),
    )

    def test_whole_reading_without_the_exclusions_is_kept(self):
        self.assertTrue(self.KEPT)
        for glob, target in self.KEPT:
            for mode in ("default", "auto"):
                with self.subTest(glob=glob, mode=mode):
                    r = self._grep({"pattern": "x", "glob": glob}, mode=mode)
                    self.assertEqual(_decision(r), "deny")
                    self.assertIn(f"matched_target: {target}\n", _reason(r))

    # 除外の片だけでは当たらない形。読み直さず、判定も文面 (書いたままの glob を名指す)
    # も 0.36.11 と同じ deny
    NOT_REREAD = (
        # 除外の片を単独で読んでも機密名でない。除外でない片との連結でだけ当たる
        # (``credentials*.json`` / ``service-account*.json``)
        "credentials,!x.json",
        "credentials,!credentials.json",
        "service-account,!x.json",
        "credentials,!x,a.json",
        "credentials !x a.json",
        # 全体の末尾が ``.example`` でなくなり、``!*.example`` の除外が外れて ``.env.*`` に当たる
        ".env.example,!node_modules",
        ".env.example !.git",
        # 片は ``!{.env`` と ``}``。全体は ``{.env, }`` を展開して ``!.env`` に当たる
        "!{.env, }",
        # 機密名の除外の片 (``!x.pem``) はあるが、除外の片だけの文字列 (``!x.pem,!x.json`` /
        # ``!x.pem,!a``) は当たらない。全体の deny は上と同じ連結で起きている
        "credentials,!x.pem,!x.json",
        ".env.example,!x.pem,!a",
    )

    def test_deny_made_by_joining_with_other_pieces_is_kept(self):
        self.assertTrue(self.NOT_REREAD)
        for glob in self.NOT_REREAD:
            for mode in ("default", "auto"):
                with self.subTest(glob=glob, mode=mode):
                    r = self._grep({"pattern": "x", "glob": glob}, mode=mode)
                    self.assertEqual(_decision(r), "deny")
                    self.assertIn(f"matched_target: {glob}\n", _reason(r))

    def test_exclusions_only_string_without_a_sensitive_piece_is_kept(self):
        """除外の片だけの文字列が当たっても、単独で機密名に当たる除外の片が無ければ読み直さない。

        利用者の rule ``*.bak,!tmp`` は ``!x.bak,!tmp`` に当たるが、``!x.bak`` と ``!tmp`` の
        どちらも単独では当たらない。緩めるのは、片が全部除外のときと、除外の片が単独で
        機密名に当たるときだけ。
        """
        local = Path(self.home) / ".claude" / "sensitive-files-guardrail"
        local.mkdir(parents=True)
        (local / "patterns.local.txt").write_text("*.bak,!tmp\n")
        glob = "notes.txt,!x.bak,!tmp"
        r = self._grep({"pattern": "x", "glob": glob})
        self.assertEqual(_decision(r), "deny")
        self.assertIn(f"matched_target: {glob}\n", _reason(r))
        # 片が全部除外なら、同じ rule でも名前として判定しない
        self.assertTrue(output.is_allow(self._grep({"pattern": "x", "glob": "!x.bak,!tmp"})))

    def test_uncertain_path_with_an_exclusion_only_glob_is_the_path_verdict(self):
        """path が symlink で判定できないとき、除外の片だけで当たる glob は path 単独と同じ。

        0.36.11 は deny。ripgrep は明示したファイルに ``--glob`` の除外を当てないので、
        0.36.11 の deny は除外の片を名前として読んだ結果だった。除外でない片との連結で
        当たる形は 0.36.11 と同じ deny。
        """
        target = Path(self.tmp) / "real.txt"
        target.write_text("JWT_SECRET=dummy\n")
        os.symlink(target, Path(self.tmp) / "link.env")
        alone = {
            mode: _decision(self._grep({"pattern": "x", "path": "link.env"}, mode=mode))
            for mode in ("default", "auto", "bypassPermissions")
        }
        self.assertEqual(alone, {"default": "ask", "auto": "ask", "bypassPermissions": "deny"})
        for glob in ("!.env", "a.txt,!.env"):
            for mode, expected in alone.items():
                with self.subTest(glob=glob, mode=mode):
                    r = self._grep(
                        {"pattern": "x", "path": "link.env", "glob": glob}, mode=mode
                    )
                    self.assertEqual(_decision(r), expected)
        r = self._grep({"pattern": "x", "path": "link.env", "glob": "credentials,!x.json"})
        self.assertEqual(_decision(r), "deny")
        self.assertIn("matched_target: credentials,!x.json\n", _reason(r))

    def test_exclude_hint_does_not_recommend_double_bang(self):
        """DoD: 除外の案内が ``!!`` を勧めない。案内どおりに足すと外れる。

        0.36.11 は ``!x.secret,credentials,a.json`` で ``!!x.secret,credentials,a.json`` を
        勧めていた (``!`` で始まる文字列全体を名指していた)。
        """
        glob = "!x.secret,credentials,a.json"
        reason = _reason(self._grep({"pattern": "x", "glob": glob}))
        self.assertNotIn("`!!", reason)
        self.assertIn("`!credentials,a.json`", reason)
        local = Path(self.home) / ".claude" / "sensitive-files-guardrail"
        local.mkdir(parents=True)
        (local / "patterns.local.txt").write_text("!credentials,a.json\n")
        self.assertTrue(output.is_allow(self._grep({"pattern": "x", "glob": glob})))

    def test_whole_reading_pause_is_kept(self):
        """全体の読みが ask の形は 0.36.11 と同じ ask (deny だけを外す。チケットの決定の範囲)。"""
        for glob in ("!*.py", "a.txt,!*.py", "!.env*", "!*"):
            with self.subTest(glob=glob):
                self.assertEqual(_decision(self._grep({"pattern": "x", "glob": glob})), "ask")


class TestGrepGlobEscapes(BaseGrep):
    """片を ripgrep と同じくエスケープを解いた形でも判定する (0.36.10)。

    ripgrep (globset) は POSIX で ``\\x`` を「x そのもの」と読む (rg 16.0.0 実測:
    ``--glob '\\.npmrc'`` は gitignore 済みの ``.npmrc`` の一致行を返した)。0.36.9 までは
    ``\\.npmrc`` をバックスラッシュ込みの名前として読み、全 mode で allow だった。
    ``\\.env`` / ``server\\.pem`` は ``*.env`` / ``*.pem`` の ``*`` がバックスラッシュに
    一致して、たまたま deny だった。
    """

    # (片, POSIX で解いた形)。Windows では常に片のまま
    UNESCAPE_CASES = (
        ("\\.npmrc", ".npmrc"),
        (".np\\mrc", ".npmrc"),
        ("id_rs\\a", "id_rsa"),
        (".e\\nv", ".env"),
        ("*\\.env", "*.env"),
        ("\\.env*", ".env*"),
        ("sub\\/.env", "sub/.env"),
        ("\\!.env", "!.env"),
        ("a.txt", "a.txt"),
        # ワイルドカード・波括弧・文字クラス・区切りの記号の前は解かない (解くと
        # ripgrep より広く読む。``\\*.env`` は ``*.env`` という名前だけを検索する)
        ("\\*.env", "\\*.env"),
        ("\\?env", "\\?env"),
        ("\\[.env", "\\[.env"),
        ("a\\]", "a\\]"),
        ("\\{.env", "\\{.env"),
        (".env\\}", ".env\\}"),
        ("{.env\\,x}", "{.env\\,x}"),
        # ``\\\\`` は 1 単位 (次の ``\\.`` は別のエスケープ)
        ("\\\\\\.npmrc", "\\\\.npmrc"),
        # 末尾の単独のバックスラッシュ (ripgrep はエラーで検索しない) は残す
        (".env\\", ".env\\"),
        # 文字クラスの中は解かない (ripgrep もクラスの中ではエスケープと読まない)
        ("[\\!a]env", "[\\!a]env"),
        ("[\\.]env", "[\\.]env"),
        ("[a\\]b\\.c", "[a\\]b.c"),
        ("[]a\\.b]", "[]a\\.b]"),
        ("[!]a\\.b]", "[!]a\\.b]"),
        ("[^]a\\.b]", "[^]a\\.b]"),
        # 閉じていない ``[`` は文字クラスではない
        ("[\\.npmrc", "[.npmrc"),
    )

    def test_unescape_matches_ripgrep(self):
        self.assertTrue(self.UNESCAPE_CASES)
        for piece, posix in self.UNESCAPE_CASES:
            with self.subTest(piece=piece):
                self.assertEqual(grep_handler._unescape_like_rg(piece, windows=False), posix)
                self.assertEqual(grep_handler._unescape_like_rg(piece, windows=True), piece)

    def test_platform_default(self):
        self.assertEqual(
            grep_handler._unescape_like_rg("\\.npmrc"),
            grep_handler._unescape_like_rg("\\.npmrc", windows=os.name == "nt"),
        )

    # (glob, 同じ応答になるはずのエスケープの無い glob)
    SAME_AS_UNESCAPED = (
        ("\\.npmrc", ".npmrc"),
        (".np\\mrc", ".npmrc"),
        ("\\.netrc", ".netrc"),
        ("\\.pypirc", ".pypirc"),
        ("id_rs\\a", "id_rsa"),
        ("\\.env", ".env"),
        ("server\\.pem", "server.pem"),
        (".e\\nv", ".env"),
        ("*\\.env", "*.env"),
        ("\\.env*", ".env*"),
        ("sub/\\.env", "sub/.env"),
        ("{\\.env,x}", "{.env,x}"),
        ("*.py,\\.npmrc", ".npmrc"),
        ("a.txt \\.npmrc", ".npmrc"),
    )

    @unittest.skipIf(os.name == "nt", "Windows ではバックスラッシュをエスケープと読まない")
    def test_escaped_glob_gets_the_response_of_the_unescaped_glob(self):
        """DoD: ``\\.npmrc`` などが、エスケープの無い形と同じ判定・同じ文面になる。"""
        self.assertTrue(self.SAME_AS_UNESCAPED)
        for glob, plain in self.SAME_AS_UNESCAPED:
            for mode in ("default", "auto", "bypassPermissions"):
                with self.subTest(glob=glob, mode=mode):
                    alone = self._grep({"pattern": "x", "glob": plain}, mode=mode)
                    self.assertEqual(_decision(alone), "deny")
                    self.assertEqual(
                        self._grep({"pattern": "x", "glob": glob}, mode=mode), alone
                    )

    @unittest.skipIf(os.name == "nt", "Windows ではバックスラッシュをエスケープと読まない")
    def test_uncertain_path_with_an_escaped_glob(self):
        os.symlink(".env", os.path.join(self.tmp, "link.env"))
        alone = self._grep({"pattern": "x", "path": "link.env", "glob": ".npmrc"})
        self.assertEqual(_decision(alone), "deny")
        self.assertEqual(
            self._grep({"pattern": "x", "path": "link.env", "glob": "\\.npmrc"}), alone
        )

    @unittest.skipIf(os.name == "nt", "Windows ではバックスラッシュをエスケープと読まない")
    def test_escaped_wildcards_keep_the_unsolved_reading(self):
        """解かない記号の前のエスケープは 0.36.9 と同じ読み (ask の三態)。

        ``[\\!a]env`` は ripgrep では ``\\`` / ``!`` / ``a`` のどれか + ``env`` で、``.env`` を
        検索しない。クラスの中まで解くと否定の ``[!a]env`` になり deny に倒れる。
        """
        for glob, default, auto_note in (
            ("*\\.pem", "ask", True),
            ("\\*.env", "ask", True),
            ("\\[.env", "ask", True),
            ("{.env\\,x}", "ask", False),
            ("[\\!a]env", "ask", False),
        ):
            with self.subTest(glob=glob):
                self.assertEqual(_decision(self._grep({"pattern": "x", "glob": glob})), default)
                r = self._grep({"pattern": "x", "glob": glob}, mode="auto")
                self.assertTrue(output.is_allow(r))
                self.assertEqual(bool(output.additional_context_of(r)), auto_note)

    @unittest.skipIf(os.name == "nt", "Windows ではバックスラッシュをエスケープと読まない")
    def test_unsolved_reading_deny_is_kept(self):
        """解く前の形 (0.36.9) の deny も和に入れる (旧 deny → 新 allow を 0 件)。

        利用者が ``!.env`` で ``.env`` を除外していても、``\\.env`` は解く前の形が
        ``*.env`` に当たるので 0.36.9 と同じ deny のまま。文面は当たった解く前の形を
        名指す (``!\\.env`` を足せば外れる)。
        """
        local = Path(self.home) / ".claude" / "sensitive-files-guardrail"
        local.mkdir(parents=True)
        (local / "patterns.local.txt").write_text("!.env\n")
        self.assertTrue(output.is_allow(self._grep({"pattern": "x", "glob": ".env"})))
        # 片が 1 つだと文字列全体の読みも同じ形を見るので、片が 2 つの形も流す
        for glob in ("\\.env", "\\.env,a.txt", "a.txt \\.env"):
            with self.subTest(glob=glob):
                r = self._grep({"pattern": "x", "glob": glob}, mode="auto")
                self.assertEqual(_decision(r), "deny")
                self.assertIn("matched_target: \\.env\n", _reason(r) + "\n")


class TestGrepDenyReason(BaseGrep):
    def test_path_reason_names_the_target_and_suggests_read(self):
        reason = _reason(self._grep({"pattern": "SECRET", "path": ".env"}))
        self.assertIn(".env", reason)
        self.assertIn("Read", reason)
        # 値も鍵名も出さない (Grep はファイルを開いていない)
        self.assertNotIn("JWT_SECRET", reason)
        # 恒久除外レシピは Bash / Edit と同じ案内が付く
        self.assertIn("patterns.local.txt", reason)
        self.assertIn("承認なしに自分で追加しないこと", reason)

    def test_glob_reason_names_the_glob(self):
        reason = _reason(self._grep({"pattern": "x", "glob": ".env*"}))
        self.assertIn(".env*", reason)

    def test_reason_fits_the_byte_budget(self):
        reason = _reason(
            self._grep({"pattern": "x", "path": ".env"})
        )
        self.assertLessEqual(
            len(reason.encode("utf-8")), output.MAX_REASON_BYTES
        )


class TestGrepFailClosed(BaseGrep):
    def test_patterns_unavailable_is_ask_or_deny(self):
        with mock.patch(
            "handlers.grep_handler.load_patterns", side_effect=OSError("boom")
        ):
            self.assertEqual(
                _decision(self._grep({"pattern": "x", "path": ".env"})), "ask"
            )
            self.assertEqual(
                _decision(
                    self._grep(
                        {"pattern": "x", "path": ".env"}, mode="bypassPermissions"
                    )
                ),
                "deny",
            )

    def test_empty_rules_allow(self):
        with mock.patch("handlers.grep_handler.load_patterns", return_value=[]):
            self.assertTrue(
                output.is_allow(self._grep({"pattern": "x", "path": ".env"}))
            )

    def test_normalize_failure_is_ask_or_deny(self):
        with mock.patch(
            "handlers.grep_handler.normalize", side_effect=ValueError("nul")
        ):
            self.assertEqual(
                _decision(self._grep({"pattern": "x", "path": ".env"})), "ask"
            )

    def test_non_string_fields_are_ignored(self):
        for ti in (
            {"pattern": "x", "path": None},
            {"pattern": "x", "path": 3},
            {"pattern": "x", "glob": []},
            {"pattern": "x", "path": "", "glob": ""},
        ):
            with self.subTest(tool_input=ti):
                self.assertTrue(output.is_allow(self._grep(ti)))

    def test_missing_tool_input_allows(self):
        r = handle({"tool_name": "Grep", "cwd": self.tmp, "permission_mode": "default"})
        self.assertTrue(output.is_allow(r))

    def test_handler_is_reachable_from_module_namespace(self):
        # ``__main__._dispatch`` が ``handlers.grep_handler.handle`` を呼ぶ契約
        self.assertTrue(callable(grep_handler.handle))


if __name__ == "__main__":
    unittest.main()
