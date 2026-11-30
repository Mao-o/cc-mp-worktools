"""hook が読み書きする自分のファイルを、待たずに開き、通常のファイルだけを使う (0.36.7)。

hook は patterns・git の pointer・ログ・Stop の報告済み集合 (stop-ack) を毎回開く。どれかが
FIFO だと、普通に開いた open は相手 (読みなら書き手、書きなら読み手) を待って戻らず、hook が
Claude Code の hook timeout で打ち切られる (打ち切られた hook の出力は捨てられ、ツール呼出は
検証されずに通る。Stop は block が届かない)。``/dev/zero`` のようなデバイスは読み終わらない。

ここでは開き方を 1 つにまとめる: ``O_NONBLOCK`` で開き、``fstat`` で通常のファイルと確かめて
から使う。

- 読みの open は書き手がいなくてもすぐ戻り、``fstat`` で FIFO と分かる
- 書きの open は読み手がいなければ ``ENXIO`` (``OSError``) ですぐ失敗し、読み手がいれば
  開けて ``fstat`` で FIFO と分かる
- 通常のファイルでないもの (FIFO・デバイス・ディレクトリ・socket) は使わずに閉じ、
  ``NotRegularFileError`` (``OSError``) を投げる。どの呼出元も「読めない・書けない」として
  扱い、判定を緩める側には倒さない (patterns は読めない tier、git の pointer は読めない
  pointer、stop-ack は記録が無い = block する側、ログは書かずに続け、ローテーションの lock は
  ローテーションを譲る)
- symlink は開くときに辿るので、通常のファイルを指す symlink は今までどおり使える
- 確かめるのは開いた fd なので、確かめた後に別のものへ差し替わっても使うのは確かめた実体

通常のファイルの読み書きは ``O_NONBLOCK`` の影響を受けない。``O_BINARY`` も立てる (Windows の
C ランタイムに改行を変換させない。改行の読み替えは上に被せるテキストモードの wrapper が
``open()`` と同じく行う)。どちらも無い OS では 0。

0.36.5 (git の pointer) と 0.36.6 (patterns) は同じ手順を 2 か所に書いていた。0.36.7 でログと
stop-ack にも同じ型の穴が残っていたので、手順をここに寄せて 4 つの読み書きが同じものを使う。
"""
from __future__ import annotations

import os
import stat
from typing import Union

_PathLike = Union[str, "os.PathLike[str]"]

_EXTRA_FLAGS = getattr(os, "O_BINARY", 0) | getattr(os, "O_NONBLOCK", 0)


class NotRegularFileError(OSError):
    """開いたものが通常のファイルでない (FIFO・デバイス・ディレクトリ・socket)。

    ``OSError`` の subclass なので、呼出元の「読めない・書けない」の扱い (``except OSError``)
    にそのまま乗る。``FileNotFoundError`` の subclass にはしない (「無い」と「あるが使えない」を
    区別する呼出元がある: patterns の user tier は「無い」ときだけ旧パスへ fallback する)。
    """


def open_regular_nonblocking(path: _PathLike, flags: int, mode: int = 0o666) -> int:
    """``path`` を待たずに開き、通常のファイルなら fd を返す。

    ``flags`` は ``os.O_RDONLY`` や ``os.O_WRONLY | os.O_CREAT | os.O_APPEND`` など。
    ``O_NONBLOCK`` と ``O_BINARY`` はここで足す。``mode`` は作るときの permission
    (``open()`` と同じ既定の 0o666。umask が掛かる)。

    Raises:
        NotRegularFileError: 開けたが通常のファイルでない (fd は閉じてから投げる)
        OSError: open / fstat の失敗 (書き手のいない FIFO への書きの ``ENXIO`` を含む)
    """
    fd = os.open(path, flags | _EXTRA_FLAGS, mode)
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise NotRegularFileError("not a regular file")
    except BaseException:
        os.close(fd)
        raise
    return fd


def read_regular_text(path: _PathLike, encoding: str) -> str:
    """通常のファイルを ``encoding`` の strict な decode で全部読む。

    ``Path.read_text(encoding=...)`` と同じ読み (テキストモードの wrapper を fd に被せる:
    改行の読み替え、上限なし)。``UnicodeDecodeError`` と close の ``OSError`` はそのまま
    投げる。通常のファイルでなければ ``NotRegularFileError``。

    wrapper は ``closefd=False`` で被せ、fd は必ずここで 1 回だけ閉じる。``os.fdopen`` は
    wrapper を作る途中で失敗すると自分で fd を閉じることがあり (``FileIO`` を作った後の
    失敗)、呼出側でも閉じると 2 回閉じることになるため。
    """
    fd = open_regular_nonblocking(path, os.O_RDONLY)
    try:
        with os.fdopen(fd, "r", encoding=encoding, closefd=False) as f:
            return f.read()
    finally:
        os.close(fd)


def write_regular_text(
    path: _PathLike, text: str, encoding: str, *, append: bool, mode: int = 0o666
) -> None:
    """通常のファイルに ``text`` を書く (無ければ作る)。

    ``append`` なら追記 (``open(path, "a")`` と同じ)、そうでなければ中身を置き換える
    (``open(path, "w")`` と同じ)。改行の読み替えも ``open()`` と同じ。通常のファイルで
    なければ書かずに ``NotRegularFileError``、読み手のいない FIFO は ``ENXIO`` の
    ``OSError``。fd の閉じ方は ``read_regular_text`` と同じ。
    """
    flags = os.O_WRONLY | os.O_CREAT | (os.O_APPEND if append else os.O_TRUNC)
    fd = open_regular_nonblocking(path, flags, mode)
    try:
        with os.fdopen(
            fd, "a" if append else "w", encoding=encoding, closefd=False
        ) as f:
            f.write(text)
    finally:
        os.close(fd)
