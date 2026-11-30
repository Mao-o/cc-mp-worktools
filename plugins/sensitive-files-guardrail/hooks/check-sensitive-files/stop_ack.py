"""Stop hook の session 単位 once-only 化 (0.19.0, 内部バックログ)。

Stop hook は ``stop_hook_active`` しか見ず「報告済みかどうか」の状態を持たなかった
ため、tracked 機密ファイルを「意図的に管理対象とする」と承認しても、次ターン
以降も同じ file set で毎回 block し続けていた (Next.js 慣例の ``.env`` commit /
committed CA 証明書 / direnv の ``.envrc`` など「tracked が正」な repo で 0.14.0
離脱と同型の体験)。

ここでは **session 単位** で「報告済みの (status, path) 集合」を HOME 側に記録し、
現在の集合が報告済み集合の部分集合なら block を省略する。新しいファイルが増えた
(または untracked → tracked のように status が変わった) ときだけ再 block する。

- 置き場: ``~/.claude/sensitive-files-guardrail/stop-ack/<session_id>``。
  ``patterns.local.txt`` と同じ ``Path.home()`` 基準 (plugin cache の更新で
  消えず、テストは ``HOME`` 差し替えで隔離できる)。
- 内容: 1 行 1 エントリの sha256 hex digest (``"<status>\\t<絶対パス>"`` の
  digest)。path を平文で HOME 側に残さないため (ログ規則と同じ方針)。鍵を
  ``realpath(<repo root>)`` + ``<prefix><path>`` (root だけ物理パスに正規化し、
  entry は lexical なまま) にするのは、``git ls-files`` が cwd 相対で出力するため
  (1) 別 repo の同じ相対 path を報告済みと誤認しない、(2) root とサブディレクトリ
  (``git rev-parse --show-prefix`` を前置) で同じ物理ファイルが別 digest にならない
  (Codex R2 P2-2)、(3) superproject から ``--recurse-submodules`` で拾った
  ``sub/.env`` と submodule 内 cwd (toplevel が submodule root に変わる) で拾った
  ``.env`` が同じ digest になる (Codex R4 P2-1)、(4) 別 repo の ``.env`` symlink が
  同じ共有ファイルを指しても digest は別のまま (entry を dereference すると 1 つ目
  の ack で 2 つ目の通知が消える、Codex R5 P2-1)、を同時に満たすため。
- 失敗 (読取 / 書込 / mkdir 不能 / 壊れた内容 / 通常のファイルでない state) は
  全て「状態なし」扱い (= 従来通り block)。state 機構の不具合で block が
  **消える** 方向には倒さない。state と一時ファイルは待たずに開く (FIFO でも
  止まらない、0.36.7。``_shared.nonblocking``)。
- 古い session ファイルは書込み時に best-effort で GC する (最後の block から
  7 日。内容が digest 行だけの「自分が書いた形」のファイルのみ削除)。
- 読取 / 書込失敗は ``warn`` callback で stderr に可視化する (判定は block 側)。
"""
from __future__ import annotations

import hashlib
import os
import re
import time
from pathlib import Path
from typing import Callable, Iterable

from _shared.nonblocking import read_regular_text, write_regular_text

_STATE_SUBPATH = Path(".claude") / "sensitive-files-guardrail" / "stop-ack"

# 「直前の Stop でこの hook が block を返した (= ターンを継続させた)」印の置き場
# (0.36.0)。1 session 1 個の空ファイル。報告済み集合 (``stop-ack``) とは別の
# ディレクトリに置く: 同じディレクトリだと session_id の文字種 (``.`` を許す) と
# 名前が衝突しうるため。
_CONTINUED_SUBPATH = Path(".claude") / "sensitive-files-guardrail" / "stop-continued"

# session_id に許す文字種 (ファイル名にそのまま使うため)。Claude Code の
# session_id は UUID だが hook input は外部入力なので、path 区切り / ``..`` /
# dotfile を弾く (先頭は英数字のみ)。
_SESSION_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.\-]{0,127}$")

# 1 行 1 digest (sha256 hex)。これ以外の行は壊れた state として無視する。
_DIGEST_RE = re.compile(r"^[0-9a-f]{64}$")

# GC で削除してよい「自分が書いた state」と見なす上限サイズ。digest 64 文字 ×
# 数百行でも数十 KB に収まる。これを超えるファイルは他人のものとして触らない。
_STATE_FILE_MAX_BYTES = 64 * 1024

# 古い session の state を書込み時に掃除する TTL (秒)。session は日に何度も
# 作られるため、放置すると小ファイルが無限に溜まる。
_GC_TTL_SECONDS = 7 * 24 * 60 * 60


def resolve_state_dir() -> Path:
    """state ディレクトリ ``~/.claude/sensitive-files-guardrail/stop-ack`` を返す。

    ``_shared.patterns._resolve_local_patterns_path`` と同じ ``Path.home()`` 基準。
    """
    return Path.home() / _STATE_SUBPATH


def sanitize_session_id(raw: object) -> str | None:
    """hook input の ``session_id`` をファイル名として安全な形に検証する。

    str でない / 空 / 許可外文字 (path 区切り等) / 長すぎる / 先頭 ``.`` の
    いずれかなら None (= session 状態を使わず従来通り毎回 block)。
    """
    if not isinstance(raw, str):
        return None
    if not _SESSION_ID_RE.match(raw):
        return None
    return raw


def _physical_path(scope: str, prefix: str, path: str) -> str:
    """digest 鍵に使う絶対パス。

    ``scope`` (repo root) があれば **root だけ** ``os.path.realpath`` で物理パスに
    正規化し (symlink 経由の cwd / submodule root を畳む)、``prefix + path`` は
    lexical (``os.path.normpath``) なまま結合する。entry 側を dereference しない
    のは、別 repo の ``.env`` symlink が同じ共有ファイルを指すとき同じ鍵に潰れて
    1 つ目の ack で 2 つ目の repo の通知が抑止されるのを防ぐため (Codex R5
    P2-1)。``scope`` が無ければ (単体テスト等) ``prefix + path`` の normpath だけ
    で、プロセスの cwd には依存しない。
    """
    joined = os.path.join(prefix, path) if prefix else path
    if not scope:
        return os.path.normpath(joined)
    return os.path.normpath(os.path.join(os.path.realpath(scope), joined))


def digest_entries(
    entries: Iterable[dict], scope: str = "", prefix: str = ""
) -> set[str]:
    """``find_sensitive_files`` の戻り値を
    ``{sha256("<status>\\t<物理絶対パス>")}`` に畳む。

    path を平文で HOME 側に残さないため digest 化する。status を含めるのは
    untracked → tracked (``git rm --cached`` が必要になる) のような変化を
    「新しい事象」として再 block するため。鍵は ``realpath(scope)`` + ``prefix/path``
    (``scope`` = repo root、``prefix`` = cwd の root からの相対 =
    ``git rev-parse --show-prefix``。root のみ物理パスに正規化、entry は
    lexical)。``git ls-files`` は cwd 相対で出力するため、(1) 別 repo の同じ相対
    path、(2) root とサブディレクトリ (Codex R2 P2-2)、(3) superproject から
    ``--recurse-submodules`` で見た ``sub/.env`` と submodule 内 cwd (toplevel が
    submodule root) で見た ``.env`` (Codex R4 P2-1) が、いずれも同じ物理ファイル
    なら同じ digest になり、(4) 別 repo の ``.env`` symlink が同じ共有ファイルを
    指しても別 digest のまま (Codex R5 P2-1)。
    """
    digests: set[str] = set()
    for entry in entries:
        physical = _physical_path(scope, prefix, str(entry.get("path", "")))
        key = f"{entry.get('status', '')}\t{physical}"
        # ``surrogateescape``: git 出力を無損失 decode したパス (非 UTF-8 のバイト) を
        # 元のバイト列に戻して digest する。strict だと ``UnicodeEncodeError``、
        # ``replace`` だと別のパスと digest が衝突する (0.34.1)
        digests.add(hashlib.sha256(key.encode("utf-8", "surrogateescape")).hexdigest())
    return digests


def _state_file(session_id: str) -> Path:
    return resolve_state_dir() / session_id


def load_acked(
    session_id: str, warn: Callable[[str], None] | None = None
) -> set[str]:
    """session の報告済み digest 集合を読む。

    不在は空集合 (通常の初回)。読取失敗 / decode 失敗も空集合だが ``warn`` に
    ``load:<ExcName>`` を渡して可視化する (判定は「状態なし」= block 側)。
    digest 形式でない行は無視する。

    state は**待たずに開き、通常のファイルだけを読む** (0.36.7)。0.36.6 までは
    ``Path.read_text`` で開いていたので、state が書き手のいない FIFO だと open が
    書き手を待って戻らず、Stop hook が hook timeout (15 秒) で打ち切られて block
    が届かなかった。通常のファイルでないもの (FIFO・デバイス・ディレクトリ) は
    読まずに ``load:NotRegularFileError`` を渡して空集合 (= 記録が無い、block 側)。
    """
    try:
        text = read_regular_text(_state_file(session_id), "utf-8")
    except FileNotFoundError:
        return set()
    except (OSError, UnicodeDecodeError) as e:
        if warn is not None:
            warn(f"load:{type(e).__name__}")
        return set()
    acked: set[str] = set()
    for line in text.splitlines():
        stripped = line.strip()
        if _DIGEST_RE.match(stripped):
            acked.add(stripped)
    return acked


def save_acked(
    session_id: str,
    digests: set[str],
    warn: Callable[[str], None] | None = None,
) -> None:
    """session の報告済み digest 集合を書く (best-effort)。

    書込み失敗は「次回も block する」方向にしか倒れないので hook の結果には
    影響させないが、``warn`` に ``save:<ExcName>`` を渡して可視化する。一時
    ファイル経由の ``os.replace`` で途中状態を読ませない。書込み後に古い
    session ファイルを GC する。

    一時ファイルは**待たずに開き、通常のファイルにだけ書く** (0.36.7)。0.36.6 までは
    ``Path.write_text`` で開いていたので、一時ファイルのパスが読み手のいない FIFO
    だと open が読み手を待って戻らず、block を送出した後の hook が hook timeout で
    打ち切られていた (打ち切られた hook の出力は捨てられるので、送出した block も
    届かない)。通常のファイルでないもの (FIFO・デバイス・ディレクトリ) には書かずに
    ``save:<ExcName>`` (次回も block する側)。
    """
    state_dir = resolve_state_dir()
    try:
        state_dir.mkdir(parents=True, exist_ok=True)
        tmp = state_dir / f".{session_id}.tmp"
        write_regular_text(
            tmp, "".join(f"{d}\n" for d in sorted(digests)), "utf-8", append=False
        )
        os.replace(tmp, _state_file(session_id))
    except OSError as e:
        if warn is not None:
            warn(f"save:{type(e).__name__}")
        return
    _gc_stale(state_dir, keep=session_id)


def _looks_like_state_file(path: Path) -> bool:
    """``save_acked`` が書いた形 (小さく、全行が digest) か。

    GC は「自分が書いたもの」だけを消す。名前は session_id 形式なら何でも通る
    (英数字 + ``._-`` だけの名前は珍しくない) ので、内容で判定する。空ファイル
    (書込み途中の ``.tmp`` 等) は state 扱い。読みは ``load_acked`` と同じ
    (待たずに開き、通常のファイルだけを読む。0.36.7)。呼出元の ``_gc_stale`` は
    先に ``is_file()`` で通常のファイルだけに絞っているが、絞った後に FIFO へ
    差し替わっても止まらない。
    """
    try:
        if path.stat().st_size > _STATE_FILE_MAX_BYTES:
            return False
        text = read_regular_text(path, "utf-8")
    except (OSError, UnicodeDecodeError):
        return False
    return all(
        _DIGEST_RE.match(line.strip())
        for line in text.splitlines()
        if line.strip()
    )


def _gc_stale(state_dir: Path, keep: str, now: float | None = None) -> None:
    """TTL を過ぎた session state を削除する (best-effort、失敗は黙殺)。

    ``keep`` (今書いた session) は mtime に関わらず残す。削除対象は
    ``_looks_like_state_file`` が True の regular file のみ (同じ dir に誰かが
    置いた別ファイルは触らない)。``now`` はテスト用。
    """
    threshold = (now if now is not None else time.time()) - _GC_TTL_SECONDS
    try:
        entries = list(state_dir.iterdir())
    except OSError:
        return
    for entry in entries:
        if entry.name == keep:
            continue
        try:
            if (
                entry.is_file()
                and entry.stat().st_mtime < threshold
                and _looks_like_state_file(entry)
            ):
                entry.unlink()
        except OSError:
            continue


# --------------------------------------------------------------------------
# 再帰防止の 1 ビット (0.36.0)
# --------------------------------------------------------------------------
#
# ``stop_hook_active`` は「この Stop の前に**どれかの** Stop hook がターンを継続
# させた」ことしか示さない。``/goal`` は session スコープの Stop hook でターンを
# 継続させるので、その 2 ターン目以降の Stop も true で届く (CLI 2.1.306 の nested
# ``claude -p "/goal ..."`` で実測: 1 ターン目だけ false)。true で一律に skip すると、
# ゴールの終わりまで Stop の報告が 1 回も出ない。そこで skip するのは「直前の Stop で
# **この hook が** block を返した」ときだけにし、その事実を session ごとの印で持つ。


def _continued_file(session_id: str) -> Path:
    return Path.home() / _CONTINUED_SUBPATH / session_id


def take_continued(
    session_id: str, warn: Callable[[str], None] | None = None
) -> bool:
    """直前の Stop でこの hook が block を返したか。読んだら印を消す。

    **Stop のたびに呼ぶ** (``stop_hook_active`` が false の Stop でも)。skip の
    対象は「block した次の Stop」1 回だけで、印を残すと後の ``/goal`` の継続でも
    skip が続く。中断などで block 後の Stop が来なかった場合も、次の Stop で消える。

    印が無ければ False。消せない (``FileNotFoundError`` 以外の OSError) ときは
    True を返し ``warn`` に ``continued_take:<ExcName>`` を渡す: 再帰防止を外す
    方向には倒さない (0.35 までの「``stop_hook_active`` なら常に skip」と同じ側)。
    """
    try:
        _continued_file(session_id).unlink()
    except FileNotFoundError:
        return False
    except OSError as e:
        if warn is not None:
            warn(f"continued_take:{type(e).__name__}")
        return True
    return True


def record_continued(
    session_id: str, warn: Callable[[str], None] | None = None
) -> bool:
    """block を送出する**直前**に呼ぶ。次の Stop の ``take_continued`` が読む。

    印を立てられたら True。書けなければ ``warn`` に ``continued_save:<ExcName>``
    を渡して False を返す。呼び出し側は False のとき、この Stop が継続中
    (``stop_hook_active=true``) なら block を出さない: 印が無いと次の Stop で
    自分の継続を見分けられず、報告済み集合も書けない HOME では同じ集合で block を
    繰り返す (0.35 までの「継続中は skip」と同じ側に倒す)。書込み後に古い印を GC
    する (``_gc_stale`` と同じ規則。空ファイルは state 形として扱われる)。
    """
    marker = _continued_file(session_id)
    try:
        marker.parent.mkdir(parents=True, exist_ok=True)
        marker.touch()
    except OSError as e:
        if warn is not None:
            warn(f"continued_save:{type(e).__name__}")
        return False
    _gc_stale(marker.parent, keep=session_id)
    return True


def discard_continued(session_id: str) -> None:
    """``record_continued`` で立てた印を消す (best-effort、失敗は黙殺)。

    block の送出に失敗したときに呼ぶ。印が残ると、次の継続中の Stop を 1 回黙って
    skip し、届かなかった報告を取りこぼす。
    """
    try:
        _continued_file(session_id).unlink()
    except OSError:
        pass
