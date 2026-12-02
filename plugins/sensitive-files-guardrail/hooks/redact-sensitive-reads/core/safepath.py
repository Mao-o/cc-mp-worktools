"""パス正規化と特殊ファイル分類 + 安全な fd ベース open。

方針:
- ``normalize`` は ``os.path.abspath`` のみ。``resolve()`` は使わない
  (symlink follow すると classify が意味を失う)
- ``classify`` は ``lstat`` で判定し follow しない
- ``open_regular`` は ``O_NOFOLLOW`` で open して ``fstat`` でサイズを取得し
  fd を返す (path の再 open を排除 → うっかり symlink follow を防ぐ)
- ``is_regular_directory`` は Edit/Write handler 向け (Step 6)。最終要素が
  symlink/special でないことだけ保証する (親ディレクトリの差し替え race は範囲外)

0.6.0 で ``open_regular`` の ``fstat`` による S_ISREG 再確認を撤廃した。
``classify`` 済み regular path のみを呼ぶ契約は維持され、敵対的 race
(open 直前の差し替え) は思想 1 の対象外。

Windows 分岐:
- ``O_NOFOLLOW`` / ``O_CLOEXEC`` が無い環境では fallback。最終要素の symlink 検知は
  lstat 判定に依存する (classify ステップで落とす前提)。
"""
from __future__ import annotations

import os
import re
import stat
from pathlib import Path
from typing import Literal

Classification = Literal[
    "regular", "symlink", "directory", "special", "missing", "error",
]


def normalize(raw: str, cwd: str) -> Path:
    """相対→絶対正規化のみ。resolve はしない。"""
    if os.path.isabs(raw):
        return Path(os.path.normpath(raw))
    return Path(os.path.normpath(os.path.join(cwd, raw)))


# ECMAScript の ``String.prototype.trim`` が落とす文字 (WhiteSpace + LineTerminator)。
# Python の ``str.strip()`` とは集合が違う: U+FEFF を落とさず、U+001C〜U+001F /
# U+0085 を落とす。U+FEFF を落とし損ねると、CLI が除いた後のパスを検索するのに
# hook は存在しない名前として allow する向きに食い違うので、集合を明示する。
_JS_TRIM_CHARS = (
    "\t\n\v\f\r \u00a0\u1680"
    "\u2000\u2001\u2002\u2003\u2004\u2005\u2006\u2007\u2008\u2009\u200a"
    "\u2028\u2029\u202f\u205f\u3000\ufeff"
)


# Windows の Claude Code が Git Bash の表記 (``/c/...``) として読む path の先頭
# (CLI 2.1.334 の ``/^\/[a-z]\//i``)。JavaScript の ``i`` は unicode フラグが無いと
# ASCII の英字にしか当たらない。Python の ``re.I`` は ``[a-z]`` を ``ſ`` (U+017F) と
# ``K`` (U+212A) にも当てるので使わず、``[A-Za-z]`` と書く
_GIT_BASH_DRIVE_RE = re.compile(r"/[A-Za-z]/")


def expand_like_cli(raw: str, *, windows: bool = os.name == "nt") -> str:
    """Claude Code がツールの path を解決する前の展開を写す (0.36.8)。

    Grep の ``tool_input.path`` は、Claude Code が展開しないまま hook に渡し、
    実行時に展開してから検索する (CLI 2.1.334 実測。Read / Edit / Write の
    ``file_path`` は展開済みの絶対パスで hook に届く)。hook がそのまま cwd に
    結合すると、``~/.ssh/id_rsa`` や前後に空白の付いたパスを存在しない名前と
    読み、実際に検索されるファイルを判定し損ねる。

    CLI の展開と同じ範囲だけを行う:

    - 前後の空白を落とす (ECMAScript の ``trim`` と同じ集合)
    - ``~`` 単独と ``~/`` 始まりだけをホームに展開する。``~user`` と ``~\\``
      は展開しない (CLI も展開せず cwd 相対に読む)。``os.path.expanduser`` を
      丸ごと通すと ``~user`` まで展開して、CLI と逆向きに食い違う
    - ``~/`` の後ろの先頭の区切りは落としてから結合し、正規化する (CLI の
      ``path.join`` と同じく ``~//x`` はホーム配下の ``x``。``os.path.join`` は
      絶対パスの片で先頭からやり直すので、そのままでは ``/x`` になる)
    - ホームは CLI と同じ場所を使う (``_cli_home``。``HOME`` が空なら passwd の
      ホーム)。決められないときは展開しない
    - Windows (``windows``。既定は ``os.name == "nt"``) では、``/`` + 英字 1 文字 +
      ``/`` で始まる path を Git Bash の表記と読み、``/c/x`` を ``C:\\x`` に読み替える
      (0.36.11。CLI 2.1.334 の本体: ``/^\\/[a-z]\\//i`` に当たれば、ドライブ文字を
      大文字にし、残りの ``/`` を ``\\`` にする)。英字は ASCII だけ。``/c`` (後ろの
      ``/`` が無い)・``/cygdrive/c/...``・``//c/...`` は CLI も読み替えない。``..`` や
      重なった区切りは呼び出し側の ``normalize`` が畳む (CLI も読み替えの後に normalize
      する)。macOS / Linux の CLI は読み替えないので、``windows=False`` では何もしない

    写さないもの:

    - CLI は最後に Unicode の NFC 正規化もかける。cwd 由来の project root との
      比較が文字列で行われるので、パスだけ NFC にすると NFD のディレクトリ名
      (macOS の Finder で作った濁点入りの名前など) の下で path 形 rule の照合が
      外れる。ASCII の名前には影響しない
    """
    s = raw.strip(_JS_TRIM_CHARS)
    if s != "~" and not s.startswith("~/"):
        if windows and _GIT_BASH_DRIVE_RE.match(s):
            return s[1].upper() + ":" + s[2:].replace("/", "\\")
        return s
    home = _cli_home()
    if home is None:
        return s
    if s == "~":
        return home
    rest = s[2:].lstrip(os.sep + (os.altsep or ""))
    return os.path.normpath(os.path.join(home, rest))


def _cli_home() -> str | None:
    """Claude Code が ``~`` に使うホーム。決められなければ ``None`` (0.36.8)。

    CLI は Bun の ``os.homedir()`` を使う。POSIX では ``HOME`` が空でなければ
    それを、**空か未設定なら passwd のホーム**を返す (Bun 1.3.13 実測)。
    Python の ``os.path.expanduser`` は未設定なら passwd を引くが、空の ``HOME``
    では ``/`` を返すので、そのまま使うと CLI と別の場所 (``/x/.env``) を判定する。
    空と未設定を同じに扱い、passwd を直接引く。

    passwd も引けない (またはホームが空) ときは ``None`` を返し、呼び出し側は
    展開しない。0.36.7 と同じく cwd 相対の ``~`` として読むので、空の ``HOME``
    だけを理由に旧 deny が allow に変わる入力を作らない (``/`` に倒すと、cwd の
    ``~`` ディレクトリの下で止めていたファイルを allow に変える)。
    """
    if os.name != "nt" and not os.environ.get("HOME"):
        try:
            import pwd

            return pwd.getpwuid(os.getuid()).pw_dir or None
        except (ImportError, KeyError):
            return None
    return os.path.expanduser("~")


def classify(path: Path) -> Classification:
    """`lstat` で分類。一切 follow しない。

    ``directory`` は 0.4.2 (最初の classify 実装) から 0.27.0 まで
    ``S_ISREG`` でない側に畳まれて ``special`` (「FIFO / socket / device」の
    文面) と誤って同一視されていた (内部バックログ)。``python -m venv .env``
    等で `.env` がディレクトリになる構成は実在するため、S_ISDIR を
    S_ISREG チェックより先に明示分岐する。verdict (deny/ask) 自体は
    従来の special 経路と同じルートに合流するので変わらない —
    ``handlers/read_handler.py`` / ``handlers/edit_handler.py`` 側の
    kind 分岐だけが増える。
    """
    try:
        st = path.lstat()
    except FileNotFoundError:
        return "missing"
    except (OSError, PermissionError):
        return "error"
    mode = st.st_mode
    if stat.S_ISLNK(mode):
        return "symlink"
    if stat.S_ISDIR(mode):
        return "directory"
    if not stat.S_ISREG(mode):
        return "special"
    return "regular"


def _open_flags() -> int:
    """プラットフォームに応じた OS open フラグを組み立てる。

    0.34.0 で ``__main__`` 冒頭の「SIGALRM 非対応なら全 tool 呼出を deny」
    ゲートを撤去したため、非 UNIX でもこの関数に到達しうる。``O_NOFOLLOW`` /
    ``O_CLOEXEC`` が無い環境ではそのフラグを落とし、最終要素の symlink 検知は
    ``classify`` の lstat 判定に依存する (モジュール docstring の「Windows 分岐」)。

    ``os.O_BINARY`` (Windows のみ存在) も立てる (0.34.2)。Windows の ``os.open`` は
    これが無いと C ランタイムの**テキストモード**で開き、``os.fdopen(fd, "rb")``
    で包んでも fd 自体の読み取りで CRLF が LF に変換され、``0x1A`` (Ctrl-Z) で
    EOF 扱いになる。redaction の走査がそこで打ち切られ、``0x1A`` より後ろの行を
    見ないまま要約してしまう。
    """
    flags = os.O_RDONLY | getattr(os, "O_BINARY", 0)
    if hasattr(os, "O_NOFOLLOW"):
        flags |= os.O_NOFOLLOW
    if hasattr(os, "O_CLOEXEC"):
        flags |= os.O_CLOEXEC
    return flags


def open_regular(path: Path) -> tuple[int, int]:
    """通常ファイルの fd と総 byte 数を返す。

    classify 済みで ``regular`` のパスでのみ呼ぶこと。``O_NOFOLLOW`` で open
    して symlink follow を防ぎ、``fstat`` でサイズを取得して fd と合わせて返す。

    呼出側は必ず ``with os.fdopen(fd, "rb") as f:`` か
    ``try: ... finally: os.close(fd)`` で close 責務を担うこと。
    close に失敗したときのエラー握り潰しはしない。

    Raises:
        OSError: open 失敗、symlink 経由 (UNIX: ``ELOOP``) など
    """
    fd = os.open(os.fspath(path), _open_flags())
    try:
        st = os.fstat(fd)
    except OSError:
        os.close(fd)
        raise
    return fd, st.st_size


def is_regular_directory(path: Path) -> bool:
    """最終要素が symlink でない通常ディレクトリか判定する (Edit/Write 用)。

    Step 6 の Edit/Write handler が file_path の親を検査するときに使う。
    親ディレクトリ差し替え race (途中要素の差し替え) は範囲外。
    """
    try:
        lst = path.lstat()
    except (FileNotFoundError, OSError):
        return False
    if stat.S_ISLNK(lst.st_mode):
        return False
    return stat.S_ISDIR(lst.st_mode)
