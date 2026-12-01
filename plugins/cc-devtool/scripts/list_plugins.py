#!/usr/bin/env python3
"""marketplace の entry と、それぞれの plugin.json の要点を一覧にする (読むだけ)。

    python3 list_plugins.py [--root <marketplace root>] [--json]

列: name / version (plugin.json) / source / description (entry)。
食い違いや欠けがあれば、その行の下に `!` で書く:
- plugin.json が無い・読めない
- entry と plugin.json の name・description・keywords が違う
- version が entry 側にも書いてある (plugin.json の値が使われる。違うと validate が warning を出す)
- entry の形が壊れている (object でない、name が文字列でない、source が無い など)

壊れた marketplace を診るための道具なので、entry の形が崩れていても落ちずに一覧を出す。

exit 0 = 一覧を出した、2 = marketplace.json が無い・JSON として読めない・最上位が object でない。
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import kit_common


def _text(value: object) -> str:
    """表示用の文字列。文字列以外は JSON の形で見せる。"""
    if isinstance(value, str):
        return value
    return json.dumps(value, ensure_ascii=False)


def _row_for(entry: object, root: Path, base: Path) -> dict:
    if not isinstance(entry, dict):
        return {"name": _text(entry), "source": "", "description": "", "version": "", "issues": ["object でない entry"]}
    name = entry.get("name")
    source = entry.get("source")
    description = entry.get("description", "")
    row = {
        "name": _text(name) if name is not None else "(name なし)",
        "source": _text(source) if source is not None else "",
        "description": _text(description),
        "version": "",
        "issues": [],
    }
    if not isinstance(name, str):
        row["issues"].append("name が文字列でない" if name is not None else "name が無い")
    if "version" in entry:
        row["issues"].append(f"entry にも version ({_text(entry['version'])}) がある。plugin.json 側に一本化する")
    if source is None:
        row["issues"].append("source が無い")
        return row
    if not isinstance(source, str):
        if isinstance(source, dict):
            row["issues"].append("source が相対パスでないので plugin.json は読まない")
        else:
            row["issues"].append("source が文字列でも object でもない")
        return row
    path = root / source if source.startswith("./") else base / source
    try:
        manifest = kit_common.load_json(path / ".claude-plugin" / "plugin.json")
    except (OSError, ValueError) as exc:
        row["issues"].append(f"plugin.json を読めない ({type(exc).__name__})")
        return row
    if not isinstance(manifest, dict):
        row["issues"].append("plugin.json の最上位が object でない")
        return row
    row["version"] = _text(manifest.get("version", "")) if manifest.get("version") is not None else ""
    if not row["version"]:
        row["issues"].append("plugin.json に version が無い")
    for key in ("name", "description", "keywords"):
        if key in manifest and key in entry and manifest[key] != entry[key]:
            row["issues"].append(f"{key} が entry と plugin.json で違う")
    return row


def collect(root: Path) -> dict:
    marketplace = kit_common.load_json(root / ".claude-plugin" / "marketplace.json")
    if not isinstance(marketplace, dict):
        raise ValueError("marketplace.json の最上位が object でない")
    meta = marketplace.get("metadata")
    plugin_root = meta.get("pluginRoot") if isinstance(meta, dict) else None
    base = root / plugin_root if isinstance(plugin_root, str) and plugin_root.strip() else root
    plugins = marketplace.get("plugins", [])
    issues: list[str] = []
    if not isinstance(plugins, list):
        issues.append("plugins が配列でない")
        plugins = []
    name = marketplace.get("name", "?")
    return {
        "marketplace": _text(name),
        "issues": issues,
        "plugins": [_row_for(entry, root, base) for entry in plugins],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="marketplace の plugin を一覧にする")
    parser.add_argument("--root", default=".", help="marketplace root (既定: cwd)")
    parser.add_argument("--json", action="store_true", help="JSON で出す")
    args = parser.parse_args(argv)
    root = Path(args.root).resolve()
    try:
        data = collect(root)
    except (OSError, ValueError) as exc:
        print(f"ERROR: {root / '.claude-plugin' / 'marketplace.json'} を読めない: {exc}", file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps(data, ensure_ascii=False, indent=2))
        return 0
    print(f"[{data['marketplace']}] {len(data['plugins'])} plugins")
    for issue in data["issues"]:
        print(f"  ! {issue}")
    for row in data["plugins"]:
        print(f"  {row['name']:<28} {row['version'] or '-':<10} {row['source']:<28} {row['description']}")
        for issue in row["issues"]:
            print(f"    ! {issue}")
    if not data["plugins"]:
        print("  (plugin なし)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
