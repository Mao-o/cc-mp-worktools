#!/usr/bin/env python3
"""既存の marketplace に plugin のひな形を作り、marketplace.json に entry を足す。

    python3 new_plugin.py <plugin-name> --description <text> [--root <marketplace root>]
        [--type skill|agent|hook|command|mcp] [--author <name>] [--license <SPDX>]
        [--category <name>] [--keyword <word> ...] [--skip-marketplace-update]

- marketplace root は `--root` で受ける (既定は cwd)。root に `.claude-plugin/marketplace.json` が要る
- plugin の置き場所は `<root>/plugins/<name>`。marketplace.json に `metadata.pluginRoot` があれば
  その下に置き、entry の `source` は plugin 名だけにする
- 何かに触る前に、書き込み先をすべて実体のパス (symlink と `..` を解決した先) にし、以降はそのパスだけを使う。
  実体が `--root` の外なら、何も作らず何も書かずに exit 1。plugin の置き場所 (pluginRoot の `..`・絶対パス、
  plugins/ の symlink) と marketplace.json (ファイルの symlink、.claude-plugin/ ごとの symlink) の両方が対象。
  root の内側を指す symlink はリンク先を更新する
- plugin のディレクトリが既に在れば (symlink を含む) exit 1。中のファイルも新規作成だけで、既存の物に上書きしない
- 書き込みに失敗したら (OSError に限らない)、この実行が作ったファイルとディレクトリだけを消して exit 1。
  前から在ったディレクトリは消さない (marketplace.json は最後に書くので変わらない)
- `version` は plugin.json にだけ書く (`0.1.0`)。entry には書かない (両方に書くと plugin.json の値が
  使われ、値が食い違うと validate が warning を出す)
- `description` と `keywords` は plugin.json と entry の両方に同じ値を書く (install 前の一覧は
  entry の値を表示する)
- marketplace.json は字下げ 2 の JSON に書き直す (キーの順序は保つ)

exit 0 = 作成した、exit 1 = 作らなかった (理由を stderr に出す)。
"""
from __future__ import annotations

import argparse
import os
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


def _is_plain_plugin_root(plugin_root: str) -> bool:
    """名前だけの source を CLI が解決する pluginRoot か (2.1.337 の実測)。

    解決するのは、`/` で区切った各段が空・`.`・`..` でなく、バックスラッシュも絶対パスでもない相対パス
    (先頭の `./` と末尾の `/` は 1 つだけ可。`.` と `./` だけの指定も可)。それ以外 (`./x/../plugins`・
    root の内側を指す絶対パス・`a//b`・`./a/./b` など) では `Bare source name ... cannot resolve` の error になる。
    """
    if plugin_root in (".", "./"):
        return True
    text = plugin_root[2:] if plugin_root.startswith("./") else plugin_root
    if text.endswith("/"):
        text = text[:-1]
    if not text or "\\" in text or os.path.isabs(plugin_root):
        return False
    return all(seg not in ("", ".", "..") for seg in text.split("/"))


def _plugin_location(root: Path, marketplace: dict, name: str) -> tuple[Path, str | None]:
    """(plugin を作るディレクトリ, entry の source) を返す。

    source が None のときは、実体のパスが決まってから ``_entry_source`` で root からの相対パスにする
    (名前だけの source を CLI が解決しない pluginRoot)。
    """
    meta = marketplace.get("metadata")
    plugin_root = meta.get("pluginRoot") if isinstance(meta, dict) else None
    if isinstance(plugin_root, str) and plugin_root.strip():
        return root / plugin_root / name, (name if _is_plain_plugin_root(plugin_root) else None)
    return root / "plugins" / name, f"./plugins/{name}"


def _entry_source(root: Path, target: Path) -> str:
    """root から target への `./` で始まる相対パス (CLI は `./` で始まる source を pluginRoot に関係なく root から解決する)。"""
    return "./" + target.relative_to(os.path.realpath(root)).as_posix()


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
    if update_marketplace:
        try:
            kit_common.dump_json(marketplace)
        except ValueError as exc:
            # 何かを作る前に確かめる (書き直すと元の値を保てない。`1e400` は Infinity になり厳密な JSON でなくなる)
            raise ValueError(f"marketplace.json を同じ値で書き直せない ({exc})。有限でない数などを直してから作る") from None

    location, source = _plugin_location(root, marketplace, name)
    # 何かに触る前に、書き込み先をすべて実体のパスに解決する。以降は解決したパスだけを使う
    # (`..` を含む字面のままだと、途中に無いディレクトリがあるときに既存の plugin をすり抜け、
    # mkdir が root の外に途中のディレクトリを作る)。実体が root の外なら、何も作らずに止める
    # (clone した他人の marketplace で走らせても --root の外へは書かない)。plugin の置き場所
    # (pluginRoot の `..`・絶対パス、plugins/ の symlink) と marketplace.json (ファイルの symlink、
    # .claude-plugin/ ごとの symlink) の両方を見る。置き場所は親を解決して名前を足す
    # (plugin のディレクトリ自体が symlink なら、たどらずに「既に在る」で止める)
    writer = kit_common.Writer(root)
    try:
        target = writer.real(location.parent) / name
        writer.real(target)
    except kit_common.OutsideRootError as exc:
        raise ValueError(f"plugin の置き場所が --root の外になる: {exc}") from None
    mp_real = None
    if update_marketplace:
        try:
            mp_real = writer.real(mp_json)
        except kit_common.OutsideRootError as exc:
            raise ValueError(f"marketplace.json を書き換えられない: {exc}") from None
    if os.path.lexists(target):
        raise ValueError(f"既に在る: {target}")
    if source is None:
        source = _entry_source(root, target)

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
        # plugin のディレクトリは「無い」ときだけ作る。中のファイルも新規作成だけで、既存の物に上書きしない
        writer.make_dir(target, new=True)
        _write_plugin_files(writer, target, name, description, plugin_type, manifest, marketplace)
        if mp_real is not None:
            entry: dict = {"name": name, "source": source, "description": description}
            if category:
                entry["category"] = category
            if keywords:
                entry["keywords"] = list(keywords)
            # marketplace.json は最後に書く。ここで失敗しても置き換え前なので元の内容のまま
            writer.write_json(mp_real, {**marketplace, "plugins": [*plugins, entry]}, replace=True)
    except Exception as exc:
        # 作りかけを残すと、同じコマンドでの作り直しが「既に在る」で止まる。消すのはこの実行が作った
        # ファイルとディレクトリだけ (前から在った物は消さない)。OSError に限らず、書けない文字
        # (UnicodeEncodeError) なども同じに扱う
        writer.rollback()
        raise ValueError(f"書き込みに失敗した (この実行が作ったものは消した): {exc}") from None
    return target


def _write_plugin_files(writer: kit_common.Writer, target: Path, name: str, description: str, plugin_type: str, manifest: dict, marketplace: dict) -> None:
    def text(path: Path, body: str) -> None:
        writer.write_text(path, body)

    def js(path: Path, data: object) -> None:
        writer.write_json(path, data)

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
