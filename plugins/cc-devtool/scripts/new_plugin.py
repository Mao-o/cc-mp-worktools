#!/usr/bin/env python3
"""既存の marketplace に plugin のひな形を作り、marketplace.json に entry を足す。

    python3 new_plugin.py <plugin-name> --description <text> [--root <marketplace root>]
        [--type skill|agent|hook|command|mcp] [--author <name>] [--license <SPDX>]
        [--category <name>] [--keyword <word> ...] [--skip-marketplace-update]

- marketplace root は `--root` で受ける (既定は cwd)。root に `.claude-plugin/marketplace.json` が要る
- plugin の置き場所は `<root>/plugins/<name>`。marketplace.json に `metadata.pluginRoot` があれば
  その下に置き、entry の `source` は plugin 名だけにする
- 書き込み先の実体 (symlink と `..` を解決した先) が `--root` の外なら、何も作らず何も書かずに exit 1。plugin の
  置き場所 (pluginRoot の `..`・絶対パス、plugins/ の symlink) と marketplace.json (ファイルの symlink、
  .claude-plugin/ ごとの symlink) の両方が対象。root の内側を指す symlink はリンク先を更新する
- 書き込みに失敗したら (OSError に限らない)、作りかけの plugin のディレクトリを消して exit 1
  (marketplace.json は最後に書くので変わらない)
- `version` は plugin.json にだけ書く (`0.1.0`)。entry には書かない (両方に書くと plugin.json の値が
  使われ、値が食い違うと validate が warning を出す)
- `description` と `keywords` は plugin.json と entry の両方に同じ値を書く (install 前の一覧は
  entry の値を表示する)
- marketplace.json は字下げ 2 の JSON に書き直す (キーの順序は保つ)

exit 0 = 作成した、exit 1 = 作らなかった (理由を stderr に出す)。
"""
from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

import kit_common

TYPES = ("skill", "agent", "hook", "command", "mcp")
INITIAL_VERSION = "0.1.0"

_README = """# {name}

{description}

## インストール

```
/plugin install {name}@{marketplace}
```

## 使い方

TODO: 何をするか・使い方・前提を書く。
"""

_SKILL_MD = """---
name: {name}
description: TODO 何をする skill かと、どんなときに使うか (利用者が口にしそうな言い回し) を書く
---

# {name}

TODO: この skill の目的を 1〜2 段落で書く。

## 手順

1. TODO
"""

_AGENT_MD = """---
name: {name}
description: TODO このエージェントに何を任せるか、いつ呼ぶかを書く
tools: Read, Grep, Glob
---

あなたは {name} エージェントです。
TODO: 役割と振る舞いを書く。
"""

_COMMAND_MD = """---
description: TODO このコマンドが何をするかを短く書く
---

TODO: スラッシュコマンドの本文を書く。
"""

_HOOK_PY = '''#!/usr/bin/env python3
"""PreToolUse(Bash) hook のひな形。stdin の JSON を読み、何もせずに通す。"""
import json
import sys


def main() -> int:
    try:
        payload = json.load(sys.stdin)
    except (ValueError, OSError):
        return 0
    _ = payload.get("tool_input", {})
    # TODO: 判定を書く。止めるときは hookSpecificOutput.permissionDecision を返す
    return 0


if __name__ == "__main__":
    sys.exit(main())
'''


def _hooks_json() -> dict:
    return {
        "hooks": {
            "PreToolUse": [
                {
                    "matcher": "Bash",
                    "hooks": [
                        {
                            "type": "command",
                            "command": 'python3 "${CLAUDE_PLUGIN_ROOT}/hooks/example.py"',
                            "timeout": 10,
                        }
                    ],
                }
            ]
        }
    }


def _mcp_json(name: str) -> dict:
    return {"mcpServers": {name: {"command": "TODO-server-command", "args": [], "env": {}}}}


def _plugin_location(root: Path, marketplace: dict, name: str) -> tuple[Path, str]:
    """(plugin を作るディレクトリ, entry の source) を返す。"""
    meta = marketplace.get("metadata")
    plugin_root = meta.get("pluginRoot") if isinstance(meta, dict) else None
    if isinstance(plugin_root, str) and plugin_root.strip():
        return root / plugin_root / name, name
    return root / "plugins" / name, f"./plugins/{name}"


def create_plugin(
    root: Path,
    name: str,
    *,
    description: str,
    plugin_type: str = "skill",
    author: str | None = None,
    license_id: str | None = None,
    category: str | None = None,
    keywords: list[str] | None = None,
    update_marketplace: bool = True,
) -> Path:
    """plugin を作り、作ったディレクトリを返す。作れないときは ValueError (理由つき)。"""
    reason = kit_common.check_plugin_name(name)
    if reason:
        raise ValueError(reason)
    if plugin_type not in TYPES:
        raise ValueError(f"--type は {' / '.join(TYPES)} のどれか: {plugin_type!r}")
    if not description.strip():
        raise ValueError("--description が空")
    mp_json = root / ".claude-plugin" / "marketplace.json"
    if not mp_json.is_file():
        raise ValueError(f"marketplace.json が無い: {mp_json} (--root で marketplace root を指す)")
    try:
        marketplace = kit_common.load_json(mp_json)
    except ValueError as exc:
        raise ValueError(f"marketplace.json が JSON として読めない: {exc}") from None
    if not isinstance(marketplace, dict):
        raise ValueError("marketplace.json の最上位が object でない")
    plugins = marketplace.get("plugins", [])
    if not isinstance(plugins, list):
        raise ValueError("marketplace.json の plugins が配列でない")
    if update_marketplace and any(isinstance(p, dict) and p.get("name") == name for p in plugins):
        raise ValueError(f"entry {name!r} は marketplace.json に既にある")

    target, source = _plugin_location(root, marketplace, name)
    # 書き込み先の実体が root の外なら、何かを作る前に止める (clone した他人の marketplace で走らせても、
    # --root の外へは書かない)。plugin の置き場所 (pluginRoot の `..`・絶対パス、plugins/ の symlink) と、
    # marketplace.json (ファイルの symlink、.claude-plugin/ ごとの symlink) の両方を見る。
    # 書く部品 (kit_common.write_json / write_text / make_dir) も同じ判定をもう一度かける
    if not kit_common.is_within(target, root):
        raise ValueError(f"plugin の置き場所が --root の外になる: {target} (metadata.pluginRoot か plugins/ の symlink を確かめる)")
    if update_marketplace:
        try:
            kit_common.ensure_within(mp_json, root)
        except kit_common.OutsideRootError as exc:
            raise ValueError(f"marketplace.json を書き換えられない: {exc}") from None
    if target.exists() or target.is_symlink():
        raise ValueError(f"既に在る: {target}")

    if author is None:
        owner = marketplace.get("owner")
        author = owner.get("name") if isinstance(owner, dict) else None
    if not author:
        raise ValueError("--author を渡す (marketplace.json の owner.name も無い)")

    manifest: dict = {
        "name": name,
        "version": INITIAL_VERSION,
        "description": description,
        "author": {"name": author},
    }
    if license_id:
        manifest["license"] = license_id
    if keywords:
        manifest["keywords"] = list(keywords)

    try:
        _write_plugin_files(root, target, name, description, plugin_type, manifest, marketplace)
        if update_marketplace:
            entry: dict = {"name": name, "source": source, "description": description}
            if category:
                entry["category"] = category
            if keywords:
                entry["keywords"] = list(keywords)
            # marketplace.json は最後に書く。ここで失敗しても置き換え前なので元の内容のまま
            kit_common.write_json(mp_json, {**marketplace, "plugins": [*plugins, entry]}, root=root)
    except Exception as exc:
        # 作りかけを残すと、同じコマンドでの作り直しが「既に在る」で止まる。target は上で
        # 「無い」ことを確かめてから作ったので、丸ごと消してよい。OSError に限らず、書けない文字
        # (UnicodeEncodeError) なども同じに扱う
        shutil.rmtree(target, ignore_errors=True)
        raise ValueError(f"書き込みに失敗した (作りかけの {target} は消した): {exc}") from None
    return target


def _write_plugin_files(root: Path, target: Path, name: str, description: str, plugin_type: str, manifest: dict, marketplace: dict) -> None:
    def text(path: Path, body: str) -> None:
        kit_common.write_text(path, body, root=root)

    def js(path: Path, data: object) -> None:
        kit_common.write_json(path, data, root=root)

    js(target / ".claude-plugin" / "plugin.json", manifest)
    mp_name = marketplace.get("name") if isinstance(marketplace.get("name"), str) else "<marketplace>"
    text(target / "README.md", _README.format(name=name, description=description, marketplace=mp_name))
    text(target / "CHANGELOG.md", f"# Changelog\n\n## {INITIAL_VERSION}\n\n初版。\n")

    if plugin_type == "skill":
        text(target / "skills" / name / "SKILL.md", _SKILL_MD.format(name=name))
    elif plugin_type == "agent":
        text(target / "agents" / f"{name}.md", _AGENT_MD.format(name=name))
    elif plugin_type == "command":
        text(target / "commands" / f"{name}.md", _COMMAND_MD)
    elif plugin_type == "hook":
        js(target / "hooks" / "hooks.json", _hooks_json())
        text(target / "hooks" / "example.py", _HOOK_PY)
    elif plugin_type == "mcp":
        js(target / ".mcp.json", _mcp_json(name))


def _next_steps(target: Path, plugin_type: str) -> list[str]:
    step = {
        "skill": f"skills/{target.name}/SKILL.md の description と手順を書く",
        "agent": f"agents/{target.name}.md の役割と tools を書く",
        "command": f"commands/{target.name}.md の本文を書く",
        "hook": "hooks/hooks.json の matcher と hooks/example.py を実装する (実発火の確かめ方は verifying-plugin-hooks skill)",
        "mcp": ".mcp.json の command / args を実在の MCP サーバーに書き換える",
    }[plugin_type]
    return [
        f"1. {step}",
        "2. README.md を書く (何をするか・使い方・前提)",
        f"3. claude plugin validate {target}",
        "4. marketplace root で claude plugin validate .",
    ]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="marketplace に plugin のひな形を作る")
    parser.add_argument("name", help="plugin 名 (kebab-case)")
    parser.add_argument("--root", default=".", help="marketplace root (既定: cwd)")
    parser.add_argument("--description", required=True, help="plugin.json と entry に書く説明")
    parser.add_argument("--type", dest="plugin_type", choices=TYPES, default="skill", help="作る部品 (既定: skill)")
    parser.add_argument("--author", help="author.name (既定: marketplace.json の owner.name)")
    parser.add_argument("--license", dest="license_id", help="SPDX の識別子 (例: MIT)。省略すると書かない")
    parser.add_argument("--category", help="entry の category")
    parser.add_argument("--keyword", dest="keywords", action="append", help="keywords (繰り返し指定)")
    parser.add_argument("--skip-marketplace-update", action="store_true", help="marketplace.json に entry を足さない")
    args = parser.parse_args(argv)

    try:
        target = create_plugin(
            Path(args.root).resolve(),
            args.name,
            description=args.description,
            plugin_type=args.plugin_type,
            author=args.author,
            license_id=args.license_id,
            category=args.category,
            keywords=args.keywords,
            update_marketplace=not args.skip_marketplace_update,
        )
    except ValueError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    print(f"plugin を作った: {target} (type: {args.plugin_type})")
    if args.skip_marketplace_update:
        print("marketplace.json は変えていない (--skip-marketplace-update)")
    print("次の手順:")
    for line in _next_steps(target, args.plugin_type):
        print(f"  {line}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
