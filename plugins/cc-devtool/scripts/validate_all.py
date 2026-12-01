#!/usr/bin/env python3
"""marketplace と、その entry が指す plugin をまとめて `claude plugin validate` にかける。

    python3 validate_all.py [--root <marketplace root>] [--strict] [--keep-directory-checks]
        [--timeout <秒>]

- 対象: `<root>` (marketplace) と、marketplace.json の entry のうち相対パスの source を持つもの
  (`metadata.pluginRoot` があれば、その下として読む)。github / url / npm などの source は
  手元に実体が無いので「対象外」として列挙するだけ
- `plugins/` 配下にあるのに entry が無いディレクトリも列挙する (entry の書き忘れ)
- `claude plugin validate` が毎回出す「Plugin directory checks ...」の塊 (README / LICENSE / icon など、
  公式の plugin directory への提出向けの検査。終了コードは変えない) は既定で落とす。
  `--keep-directory-checks` で残す
- 最終行は `OK: ...` か `FAIL: ...`。`--strict` は warning も失敗に数える

exit 0 = error なし (`--strict` なら warning もなし)、1 = あり、2 = 前提を満たさない
(`claude` が無い・marketplace.json が無い)。marketplace.json が JSON として読めないときは、entry を
たどれないので marketplace の validate だけを走らせ (CLI の error を見せるため)、その error で exit 1。
"""
from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from pathlib import Path

import kit_common

DEFAULT_TIMEOUT = 60


def _targets(root: Path, marketplace: dict) -> tuple[list[tuple[str, Path]], list[str]]:
    """(validate する (ラベル, パス) の list, 対象外にしたものの説明の list)。"""
    targets: list[tuple[str, Path]] = [("marketplace", root)]
    notes: list[str] = []
    meta = marketplace.get("metadata")
    plugin_root = meta.get("pluginRoot") if isinstance(meta, dict) else None
    base = root / plugin_root if isinstance(plugin_root, str) and plugin_root.strip() else root
    seen: set[Path] = set()
    plugins = marketplace.get("plugins")
    if plugins is None:
        plugins = []
    if not isinstance(plugins, list):
        notes.append("plugins が配列でない")
        plugins = []
    for entry in plugins:
        if not isinstance(entry, dict):
            notes.append("plugins[] に object でない要素がある")
            continue
        name = entry.get("name", "?")
        source = entry.get("source")
        if not isinstance(source, str):
            kind = source.get("source", "?") if isinstance(source, dict) else type(source).__name__
            notes.append(f"{name}: source が {kind} なので対象外 (手元に実体が無い)")
            continue
        try:
            path = (root / source if source.startswith("./") else base / source).resolve()
            is_dir = path.is_dir()
        except (OSError, ValueError, RuntimeError) as exc:  # NUL を含むパス・symlink の循環 (3.11 / 3.12) など
            notes.append(f"{name}: source のパスを解決できない ({type(exc).__name__})")
            continue
        if not is_dir:
            notes.append(f"{name}: source のディレクトリが無い ({source})")
            continue
        seen.add(path)
        targets.append((f"plugin {name}", path))
    try:
        plugins_dir = (base if base != root else root / "plugins").resolve()
        children = sorted(plugins_dir.iterdir()) if plugins_dir.is_dir() else []
    except (OSError, ValueError, RuntimeError):  # 読めない plugins/ (iterdir の PermissionError) など
        children = []
    for child in children:
        try:
            orphan = child.is_dir() and (child / ".claude-plugin" / "plugin.json").is_file() and child.resolve() not in seen
        except (OSError, ValueError, RuntimeError):  # 3.11 / 3.12 の is_file は検索できない子で PermissionError
            continue
        if orphan:
            notes.append(f"{child.name}: plugin.json はあるが marketplace.json に entry が無い")
    return targets, notes


def run_validate(claude: str, path: Path, timeout: float) -> tuple[int, str]:
    try:
        proc = subprocess.run(
            [claude, "plugin", "validate", str(path)],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            stdin=subprocess.DEVNULL,
            timeout=timeout,
        )
    except subprocess.TimeoutExpired:
        return 124, f"(validate が {timeout:g} 秒で終わらなかった)"
    return proc.returncode, (proc.stdout or "") + (proc.stderr or "")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="marketplace と plugin をまとめて validate する")
    parser.add_argument("--root", default=".", help="marketplace root (既定: cwd)")
    parser.add_argument("--strict", action="store_true", help="warning も失敗に数える")
    parser.add_argument("--keep-directory-checks", action="store_true", help="Plugin directory checks の塊を落とさない")
    parser.add_argument("--timeout", type=float, default=DEFAULT_TIMEOUT, help=f"1 回の validate の制限秒数 (既定: {DEFAULT_TIMEOUT})")
    args = parser.parse_args(argv)

    root = Path(args.root).resolve()
    claude = shutil.which("claude")
    if claude is None:
        print("ERROR: claude コマンドが PATH に無い", file=sys.stderr)
        return 2
    mp_json = root / ".claude-plugin" / "marketplace.json"
    if not mp_json.is_file():
        print(f"ERROR: marketplace.json が無い: {mp_json} (--root で marketplace root を指す)", file=sys.stderr)
        return 2
    try:
        marketplace = kit_common.load_json(mp_json)
    except ValueError as exc:
        marketplace = None
        print(f"marketplace.json が JSON として読めない: {exc}")
    if not isinstance(marketplace, dict):
        # entry を辿れないので marketplace の validate だけ走らせ、CLI の言い分を見せる
        marketplace = {}

    targets, notes = _targets(root, marketplace)
    counts = {"ok": 0, "warning": 0, "error": 0}
    for label, path in targets:
        code, output = run_validate(claude, path, args.timeout)
        shown = kit_common.strip_ansi(output).rstrip() if args.keep_directory_checks else kit_common.strip_directory_checks(output)
        level = kit_common.classify_validate(code, kit_common.strip_directory_checks(output))
        counts[level] += 1
        mark = {"ok": "✓", "warning": "⚠", "error": "✘"}[level]
        print(f"== {mark} {label}: {path}")
        if level != "ok" or args.keep_directory_checks:
            for line in shown.splitlines():
                print(f"   {line}")
    if notes:
        print("== 対象にしなかったもの・気になる点")
        for note in notes:
            print(f"   - {note}")

    summary = f"{len(targets)} 件 (ok {counts['ok']} / warning {counts['warning']} / error {counts['error']})"
    failed = counts["error"] > 0 or (args.strict and counts["warning"] > 0)
    if failed:
        print(f"FAIL: {summary}")
        return 1
    print(f"OK: {summary}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
