"""cc-devtool のスクリプトが共有する小道具 (標準ライブラリのみ)。

- 名前の検査 (kebab-case・marketplace と plugin の予約名)
- JSON の読み書き (UTF-8、字下げ 2、末尾改行、同じディレクトリでの置き換え)
- `claude plugin validate` の出力の整形と分類 (hook と一括 validate で同じ読み方をする)

ここは import される側なので、副作用 (標準出力への書き込み・プロセスの終了) を持たない。
"""
from __future__ import annotations

import errno
import json
import os
import re
import stat
import tempfile
from pathlib import Path

KEBAB_RE = re.compile(r"^[a-z][a-z0-9]*(-[a-z0-9]+)*$")

# 公式 docs (plugins/marketplace-reference) が予約名として列挙している marketplace 名。
# 2026-12-01 に確認した一覧。予約名は増える傾向があり、`claude plugin validate` も網羅しない
# (2.1.332 実測: `inline` は error、`first-party-plugins` / `healthcare` / `claudeai-foo` は何も出ない。
# 2.1.333 実測: `constructor` も何も出ない。docs では `marketplace add` が拒否する)。
# ここで弾けるのは列挙済みの名前と `claudeai-` 始まりだけで、公式の偽装と見なされる名前・
# 予約名の別綴りは検査できない。新しく作るときは docs の現行の一覧も確かめる。
RESERVED_MARKETPLACE_NAMES = frozenset(
    {
        "claude-code-marketplace",
        "claude-code-plugins",
        "claude-plugins-official",
        "claude-plugins-community",
        "claude-community",
        "anthropic-marketplace",
        "anthropic-plugins",
        "agent-skills",
        "anthropic-agent-skills",
        "knowledge-work-plugins",
        "life-sciences",
        "claude-for-legal",
        "claude-for-financial-services",
        "financial-services-plugins",
        "first-party-plugins",
        "claude-tag-plugins",
        "healthcare",
        "anthropic-plugin-directory",
        "claude-plugin-directory",
        "inline",
        "builtin",
        "skills-dir",
        "synced",
        "claude-plugin-test",
        # JavaScript のどの object にもあるメンバー名 (docs の綴りのまま)
        "constructor",
        "hasOwnProperty",
        "isPrototypeOf",
        "propertyIsEnumerable",
        "toLocaleString",
        "toString",
        "valueOf",
    }
)
RESERVED_PREFIXES = ("claudeai-",)


def check_kebab(kind: str, name: str) -> str | None:
    """kebab-case でなければ理由を返す。"""
    if not KEBAB_RE.fullmatch(name):
        return f"{kind} は kebab-case (a-z・0-9・ハイフン、先頭は英字) にする: {name!r}"
    return None


def check_marketplace_name(name: str) -> str | None:
    """marketplace 名として使えなければ理由を返す (列挙済みの予約名と接頭辞だけを見る)。"""
    reason = check_kebab("marketplace 名", name)
    if reason:
        return reason
    if name in RESERVED_MARKETPLACE_NAMES:
        return f"{name!r} は予約済みの marketplace 名 (公式 docs の一覧)"
    for prefix in RESERVED_PREFIXES:
        if name.startswith(prefix):
            return f"{name!r} は予約された接頭辞 {prefix!r} で始まる"
    return None


# plugin 名の予約 (Anthropic 自身の plugin と見間違える名前)。CLI の validate の結果から写した規則
# (2026-12-07、2.1.337 の実測。2026-12-01 の 2.1.332 / 2.1.333 の結果は同じ規則の一部)。
# error (`is reserved: it passes as one of Anthropic's own`) は、ハイフンを除いた形 (`clau-de` -> `claude`) でも照合される:
# - 名前全体が `claude` / `anthropic` / `anthropics` / `claudecode` / `claudemods` (`claude-code` / `claude-mods` の綴りでも)
# - `claude-` / `anthropic-` / `anthropics-` / `cc-plugin-` で始まる。接頭辞の字の間のハイフンは有っても無くてもよい
#   (`ccplugin-kit` / `cl-aude-notes`)。接頭辞の直後にハイフンが要る (`claudes-notes` / `cc-pluginx` は通る)
# - ハイフンを除いた形に `officialclaude` / `claudeofficial` / `officialanthropic` / `anthropicofficial` が入る
#   (`x-claudeofficial` / `officialclaudex`。`anthropicsofficial` は通る)
# warning (`reads as one of Anthropic's own`): `claude` / `anthropic` / `anthropics` がハイフンで区切った語として
# どこかに入る (`my-claude-notes` / `notes-for-claude` / `x-anthropics-y`。`official` と離れている
# `official-x-claude` もこちら)。語の一部に含むだけ (`claudenotes` / `claudes-notes` / `my-claude2` /
# `my-claudecode` / `x-claudecode`) は何も出ない
# ひな形の生成は warning の名前も作らない (warning を 0 に保つため)。網羅ではない (CLI の版で規則が変わりうる)。
# 最後は `claude plugin validate` の結果に任せる。
RESERVED_PLUGIN_PREFIXES = ("claude-", "anthropic-", "anthropics-", "cc-plugin-")
RESERVED_PLUGIN_NAMES = frozenset({"claude", "anthropic", "anthropics", "claudecode", "claudemods"})
RESERVED_PLUGIN_WORDS = frozenset({"claude", "anthropic", "anthropics"})
RESERVED_PLUGIN_OFFICIAL_PAIRS = ("officialclaude", "claudeofficial", "officialanthropic", "anthropicofficial")


def _starts_with_prefix(name: str, prefix: str) -> bool:
    """name の先頭が prefix か。prefix の字の間にハイフンが何個あっても (無くても) 同じとみなす。"""
    letters = prefix.replace("-", "")
    pos = 0
    for ch in letters:
        while pos < len(name) and name[pos] == "-":
            pos += 1
        if pos >= len(name) or name[pos] != ch:
            return False
        pos += 1
    return name[pos : pos + 1] == "-"


def check_plugin_name(name: str) -> str | None:
    """plugin 名として使えなければ理由を返す (実測で確かめた規則だけを見る。網羅ではない)。"""
    reason = check_kebab("plugin 名", name)
    if reason:
        return reason
    error_note = "Anthropic 自身の plugin と見間違える。validate が error にする"
    joined = name.replace("-", "")
    if joined in RESERVED_PLUGIN_NAMES:
        return f"{name!r} は予約された plugin 名 (ハイフンを除くと {joined!r}。{error_note})"
    for prefix in RESERVED_PLUGIN_PREFIXES:
        if _starts_with_prefix(name, prefix):
            return f"{name!r} は予約された接頭辞 {prefix!r} で始まる ({error_note})"
    for pair in RESERVED_PLUGIN_OFFICIAL_PAIRS:
        if pair in joined:
            return f"{name!r} はハイフンを除くと {pair!r} を含む ({error_note})"
    words = name.split("-")
    hit = [w for w in words if w in RESERVED_PLUGIN_WORDS]
    if hit:
        return (
            f"{name!r} は語 {hit[0]!r} を含む (Anthropic 自身の plugin と見間違える。validate が warning を出すので、"
            "warning を 0 に保つためにひな形は作らない)"
        )
    return None


def load_json(path: Path) -> object:
    """JSON のファイルを読む。通常のファイルでなければ (FIFO など。開くと書き手を待ち続ける) ValueError。"""
    if not path.is_file():
        raise ValueError(f"通常のファイルでない (無い・ディレクトリ・FIFO など): {path}")
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except RecursionError:  # 入れ子が深すぎる JSON (json.loads は ValueError でなく RecursionError を投げる)
        raise ValueError(f"入れ子が深すぎて読めない: {path}") from None
    except OSError as exc:  # 読む権限が無いなど (呼び出し側は ValueError だけを拾う)
        raise ValueError(f"読めない: {path} ({exc.strerror or exc})") from None


def dump_json(data: object) -> str:
    """字下げ 2 の JSON。有限でない数 (`1e400` を読んだ inf など) は厳密な JSON に書けないので ValueError。"""
    return json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n"


class OutsideRootError(ValueError):
    """書き込み先の実体 (symlink を解決した先) が、書いてよい範囲 (root) の外にある。"""


def resolve_within(path: Path, root: Path) -> Path:
    """path の実体 (symlink と `..` を解決した絶対パス) を返す。root の外か、解決できなければ OutsideRootError。

    ファイルシステムに触る部品 (Writer) は、書く前に必ずこれで実体のパスにし、以降はその戻り値だけを使う。
    `..` を含む字面のパスのままだと、途中に無いディレクトリがあるときに exists() が False になったり
    (既存の物をすり抜ける)、mkdir(parents=True) が字面の途中のディレクトリを root の外に作ったりする。
    """
    try:
        real = path.resolve()
        real_root = root.resolve()
    except (OSError, RuntimeError, ValueError) as exc:  # NUL を含むパス・symlink の循環 (3.11 / 3.12 は RuntimeError) など
        raise OutsideRootError(f"書き込み先の実体を確かめられない: {path} ({type(exc).__name__}: {exc})") from None
    if real != real_root and real_root not in real.parents:
        raise OutsideRootError(
            f"書き込み先の実体が --root の外にある: {path} → {real} (root: {real_root})。"
            "symlink か metadata.pluginRoot を確かめる"
        )
    return real


class Writer:
    """root の中だけに書き、この実行が新しく作ったものだけを片付けられるようにする書き込み部品。

    守ること (テストで固定している):
    - 触る前に、対象のパスを resolve_within で実体のパスにする。以降は字面のパスを使わない
    - 新しく作ったディレクトリとファイルを ``created`` に記録する。``rollback()`` はその記録にあるものだけを
      消す (ファイルは unlink、ディレクトリは空のときだけ rmdir)。前から在った物は、どの経路でも消さない
    - 既定では既に在るファイルに上書きしない (``replace=True`` のときだけ置き換える)
    """

    def __init__(self, root: Path):
        self.root = root
        self.created: list[Path] = []

    def real(self, path: Path) -> Path:
        return resolve_within(path, self.root)

    def _make_dirs(self, real: Path) -> None:
        """実体のパス real までの無いディレクトリを、上から 1 段ずつ作って記録する。"""
        missing: list[Path] = []
        current = real
        while not os.path.lexists(current):
            missing.append(current)
            current = current.parent
        for directory in reversed(missing):
            resolve_within(directory, self.root)  # root の親を作らない (root 自身は作ってよい)
            directory.mkdir()  # exist_ok にしない: 別の誰かが作った物を自分の物として記録しない
            self.created.append(directory)

    def make_dir(self, path: Path, *, new: bool = False) -> Path:
        """ディレクトリを作り、実体のパスを返す。new=True なら、既に在るとき FileExistsError (何も作らない)。"""
        real = self.real(path)
        if new and os.path.lexists(real):
            raise FileExistsError(errno.EEXIST, "既に在る", str(real))
        self._make_dirs(real)
        return real

    def write_text(self, path: Path, text: str, *, replace: bool = False) -> Path:
        """UTF-8 のテキストを書く。書けない文字 (不正なバイトの引数など) はファイルを作る前に失敗させる。"""
        return self._write(path, text.encode("utf-8"), replace=replace)

    def write_json(self, path: Path, data: object, *, replace: bool = False) -> Path:
        """字下げ 2・UTF-8・末尾改行の JSON を書く。

        replace=True で既存のファイルを置き換えるときは、同じディレクトリに一時ファイルを書いてから置き換え
        (途中で落ちても壊れた JSON を残さない)、mode を保つ。path が root の内側を指す symlink なら、リンク先を
        置き換える (symlink は残る)。新しいファイルは umask に従う (`open()` で作るのと同じ)。
        """
        return self._write(path, dump_json(data).encode("utf-8"), replace=replace)

    def _write(self, path: Path, payload: bytes, *, replace: bool) -> Path:
        real = self.real(path)
        self._make_dirs(real.parent)
        if replace and real.is_file():
            mode = stat.S_IMODE(real.stat().st_mode)
            fd, tmp = tempfile.mkstemp(prefix=f".{real.name}.", dir=str(real.parent))
            try:
                with os.fdopen(fd, "wb") as f:
                    f.write(payload)
                os.chmod(tmp, mode)
                os.replace(tmp, real)
            except BaseException:
                if os.path.exists(tmp):
                    os.unlink(tmp)
                raise
            return real
        # 新しいファイルは O_EXCL で作る (既に在れば FileExistsError。既存のファイルには上書きしない)
        fd = os.open(real, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o666)
        self.created.append(real)
        with os.fdopen(fd, "wb") as f:
            f.write(payload)
        return real

    def rollback(self) -> None:
        """この実行が作ったものを、作った順の逆に消す。記録に無いものは消さない。"""
        for path in reversed(self.created):
            try:
                if path.is_dir() and not path.is_symlink():
                    path.rmdir()  # 空のときだけ消える (rmtree しない)
                else:
                    path.unlink()
            except OSError:
                pass
        self.created.clear()


# --- `claude plugin validate` の出力 ------------------------------------------------

_ANSI_RE = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")
# CLI 2.1.332 の plugin validate は、manifest の結果とは別に「Plugin directory checks for ...」で
# 始まる塊 (README / LICENSE / icon など、公式の plugin directory への提出向けの検査) を毎回出す。
# この塊は終了コードを変えない (出力の本文にそう書いてある)。塊の終わりは最終行の判定
# (`✔ Validation passed` / `✘ Validation failed`) の手前まで、と読む。終わりの文言が変わっても
# 判定の行は残るように、塊の最後の説明文ではなく判定の行で止める。
_DIRECTORY_CHECKS_START = "Plugin directory checks for "
_VERDICT_RE = re.compile(r"^\s*[✔✘]\s*Validation (passed|failed)")
_WARNING_HEAD_RE = re.compile(r"^\s*⚠\s*Found \d+ warnings?\b")
_ERROR_HEAD_RE = re.compile(r"^\s*✘\s*Found \d+ errors?\b")


def strip_ansi(text: str) -> str:
    return _ANSI_RE.sub("", text)


def strip_directory_checks(text: str) -> str:
    """plugin directory checks の塊を落とし、連続する空行を 1 行にまとめる。"""
    out: list[str] = []
    skipping = False
    for line in strip_ansi(text).splitlines():
        if line.startswith(_DIRECTORY_CHECKS_START):
            skipping = True
            continue
        if skipping:
            if not _VERDICT_RE.match(line):
                continue
            skipping = False
        if not line.strip() and (not out or not out[-1].strip()):
            continue
        out.append(line.rstrip())
    while out and not out[-1].strip():
        out.pop()
    return "\n".join(out)


def classify_validate(returncode: int, stripped: str) -> str:
    """`error` / `warning` / `ok` のどれか。stripped は strip_directory_checks の結果を渡す。"""
    if returncode != 0:
        return "error"
    lines = stripped.splitlines()
    if any(_ERROR_HEAD_RE.match(line) for line in lines):
        return "error"
    if any(_WARNING_HEAD_RE.match(line) for line in lines):
        return "warning"
    if any("Validation passed with warnings" in line for line in lines):
        return "warning"
    return "ok"


# `  ❯ plugins[0].version: Entry declares ...` の形の 1 件。
_ITEM_RE = re.compile(r"^\s*❯\s*(?P<path>[^:]+?):\s*(?P<message>.*)$")


def parse_findings(stripped: str) -> list[dict[str, str]]:
    """error / warning の各項目を `{"level", "path", "message"}` にする。

    見出し (`✘ Found N errors:` / `⚠ Found N warnings:`) の下の `❯` の行を拾う。
    見出しの形が変わって読めないときは空の list を返す (呼び出し側は生の出力も見せる)。
    """
    findings: list[dict[str, str]] = []
    level = ""
    for line in stripped.splitlines():
        if _ERROR_HEAD_RE.match(line):
            level = "error"
            continue
        if _WARNING_HEAD_RE.match(line):
            level = "warning"
            continue
        if line[:1].strip():
            # 字下げの無い行は別の塊の見出し (`ℹ Advice ...` / `Provides:` / 判定の行など)。
            # そこから先の `❯` は error / warning ではない
            level = ""
            continue
        m = _ITEM_RE.match(line)
        if m and level:
            findings.append({"level": level, "path": m.group("path").strip(), "message": m.group("message").strip()})
    return findings
