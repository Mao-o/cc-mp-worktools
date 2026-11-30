#!/usr/bin/env python3
"""marketplace の entry と、それぞれの plugin.json の要点を一覧にする (読むだけ)。

    python3 list_plugins.py [--root <marketplace root>] [--json]

列: name / version (plugin.json) / source / description (entry)。
食い違いや欠けがあれば、その行の下に `!` で書く:
- plugin.json が無い・読めない
- entry と plugin.json の name・description・keywords が違う
- version が entry 側にも書いてある (plugin.json の値が使われる。違うと validate が warning を出す)

exit 0 = 一覧を出した、2 = marketplace.json が無い・読めない。
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import kit_common


def collect(root: Path) -> dict:
    marketplace = kit_common.load_json(root / ".claude-plugin" / "marketplace.json")
    if not isinstance(marketplace, dict):
        raise ValueError("marketplace.json の最上位が object でない")
    meta = marketplace.get("metadata")
    plugin_root = meta.get("pluginRoot") if isinstance(meta, dict) else None
    base = root / plugin_root if isinstance(plugin_root, str) and plugin_root.strip() else root
    rows = []
    for entry in marketplace.get("plugins") or []:
        if not isinstance(entry, dict):
            continue
        source = entry.get("source")
        row = {
            "name": entry.get("name", "?"),
            "source": source if isinstance(source, str) else json.dumps(source, ensure_ascii=False),
            "description": entry.get("description", ""),
            "version": "",
            "issues": [],
        }
        if "version" in entry:
            row["issues"].append(f"entry にも version ({entry['version']}) がある。plugin.json 側に一本化する")
        if not isinstance(source, str):
            row["issues"].append("source が相対パスでないので plugin.json は読まない")
            rows.append(row)
            continue
        path = root / source if source.startswith("./") else base / source
        manifest_path = path / ".claude-plugin" / "plugin.json"
        try:
            manifest = kit_common.load_json(manifest_path)
        except (OSError, ValueError) as exc:
            row["issues"].append(f"plugin.json を読めない ({type(exc).__name__})")
            rows.append(row)
            continue
        if not isinstance(manifest, dict):
            row["issues"].append("plugin.json の最上位が object でない")
            rows.append(row)
            continue
        row["version"] = str(manifest.get("version", ""))
        if not row["version"]:
            row["issues"].append("plugin.json に version が無い")
        for key in ("name", "description", "keywords"):
            if key in manifest and key in entry and manifest[key] != entry[key]:
                row["issues"].append(f"{key} が entry と plugin.json で違う")
        rows.append(row)
    return {"marketplace": marketplace.get("name", "?"), "plugins": rows}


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
    for row in data["plugins"]:
        print(f"  {row['name']:<28} {row['version'] or '-':<10} {row['source']:<28} {row['description']}")
        for issue in row["issues"]:
            print(f"    ! {issue}")
    if not data["plugins"]:
        print("  (plugin なし)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
