"""cc-devtool のスクリプトが共有する小道具 (標準ライブラリのみ)。

- 名前の検査 (kebab-case・marketplace と plugin の予約名)
- JSON の読み書き (UTF-8、字下げ 2、末尾改行、同じディレクトリでの置き換え)
- `claude plugin validate` の出力の整形と分類 (hook と一括 validate で同じ読み方をする)

ここは import される側なので、副作用 (標準出力への書き込み・プロセスの終了) を持たない。
"""
from __future__ import annotations

import json
import os
import re
import tempfile
from pathlib import Path

KEBAB_RE = re.compile(r"^[a-z][a-z0-9]*(-[a-z0-9]+)*$")

# 公式 docs (plugins/marketplace-reference) が予約名として列挙している marketplace 名。
# 2026-12-01 に確認した一覧。予約名は増える傾向があり、`claude plugin validate` も網羅しない
# (2.1.332 実測: `inline` は error、`first-party-plugins` / `healthcare` / `claudeai-foo` は何も出ない)。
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


# plugin 名の予約 (Anthropic 自身の plugin と見間違える名前)。CLI 2.1.332 の validate が出す error の
# 文面 (2026-12-01 実測) から写した規則。CLI は `ccplugin-kit` のような別綴りも弾くので、ここでの検査は
# 網羅ではない。最後は `claude plugin validate` の結果に任せる。
RESERVED_PLUGIN_PREFIXES = ("claude-", "anthropic-", "anthropics-", "cc-plugin-")
RESERVED_PLUGIN_NAMES = frozenset({"claude", "anthropic", "anthropics", "claude-code", "claude-mods"})


def check_plugin_name(name: str) -> str | None:
    """plugin 名として使えなければ理由を返す (CLI の文面にある規則だけを見る。網羅ではない)。"""
    reason = check_kebab("plugin 名", name)
    if reason:
        return reason
    if name in RESERVED_PLUGIN_NAMES:
        return f"{name!r} は予約された plugin 名 (Anthropic 自身の plugin と見間違える)"
    for prefix in RESERVED_PLUGIN_PREFIXES:
        if name.startswith(prefix):
            return f"{name!r} は予約された接頭辞 {prefix!r} で始まる (Anthropic 自身の plugin と見間違える)"
    # CLI は隣り合っていなくても弾く (2.1.332 実測: `official-x-claude` は error)
    words = set(name.split("-"))
    if "official" in words and words & {"claude", "anthropic"}:
        return f"{name!r} は 'official' と 'claude' / 'anthropic' を併記している (Anthropic 自身の plugin と見間違える)"
    return None


def load_json(path: Path) -> object:
    return json.loads(path.read_text(encoding="utf-8"))


def dump_json(data: object) -> str:
    return json.dumps(data, ensure_ascii=False, indent=2) + "\n"


def write_json(path: Path, data: object) -> None:
    """同じディレクトリに一時ファイルを書いてから置き換える (途中で落ちても壊れた JSON を残さない)。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=f".{path.name}.", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
            f.write(dump_json(data))
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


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
