#!/usr/bin/env python3
"""新しい marketplace のひな形を作る。

    python3 new_marketplace.py <dir> --owner <name> --description <text>
        [--name <marketplace name>] [--email <addr>]
        [--plugin <name> [--type skill|agent|hook|command|mcp] [--plugin-description <text>]]

- `<dir>` は作るディレクトリ (相対パスは cwd から)。既に在るとエラー
- marketplace 名は既定で `<dir>` の basename。kebab-case と、公式 docs が列挙する予約名を検査する
  (validate も予約名を網羅しないので、ここで弾けるのは列挙済みの名前だけ)
- 生成するもの: `.claude-plugin/marketplace.json` / `README.md` / `.gitignore`
- 説明は `metadata.description` に書く (現行の docs は top-level `description` を主に載せるが、
  `metadata` 下も後方互換で受理され、top-level を受理しない古い CLI でも通る)
- `--plugin` を渡すと new_plugin.py と同じ手順で最初の plugin も作る
- git の初期化はしない (必要なら作ったあとで `git init`)
- plugin を 1 つも持たない marketplace には、validate が `Marketplace has no plugins defined` の warning を出す
  (2.1.332 / 2.1.333 実測)。warning を 0 にするには `--plugin` で最初の plugin も作る
- 書き込みは `<dir>` の中だけ。途中で失敗したら、作りかけの `<dir>` を消して exit 1

exit 0 = 作成した、exit 1 = 作らなかった (理由を stderr に出す)。
"""
from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

import kit_common
import new_plugin

_GITIGNORE = """.DS_Store
*.log
*.tmp
*.swp
.env
.env.local
.env.*.local

# Claude Code の個人設定
.claude/settings.local.json

# 言語ランタイムのキャッシュ
node_modules/
.venv/
__pycache__/
*.pyc
"""

_README = """# {name}

{description}

## インストール

ローカルのディレクトリから試す:

```
/plugin marketplace add <このディレクトリへのパス>
/plugin install <plugin-name>@{name}
```

GitHub で公開したあと:

```
/plugin marketplace add <owner>/<repo>
/plugin install <plugin-name>@{name}
```

## 検証

```bash
claude plugin validate .
```
"""


def create_marketplace(
    target: Path,
    *,
    owner: str,
    description: str,
    name: str | None = None,
    email: str | None = None,
) -> Path:
    name = name or target.name
    reason = kit_common.check_marketplace_name(name)
    if reason:
        raise ValueError(reason)
    if not owner.strip():
        raise ValueError("--owner が空")
    if not description.strip():
        raise ValueError("--description が空")
    if target.exists() or target.is_symlink():
        raise ValueError(f"既に在る: {target}")

    owner_obj: dict = {"name": owner}
    if email:
        owner_obj["email"] = email
    manifest = {
        "name": name,
        "owner": owner_obj,
        "metadata": {"description": description},
        "plugins": [],
    }
    try:
        # 書いてよい範囲は target の中だけ (書く部品が実体を確かめる)
        kit_common.write_json(target / ".claude-plugin" / "marketplace.json", manifest, root=target)
        kit_common.make_dir(target / "plugins", root=target)
        kit_common.write_text(target / "README.md", _README.format(name=name, description=description), root=target)
        kit_common.write_text(target / ".gitignore", _GITIGNORE, root=target)
    except Exception as exc:
        # target は上で「無い」ことを確かめてから作ったので、丸ごと消してよい。OSError に限らず、
        # 書けない文字 (UnicodeEncodeError) なども同じに扱う
        shutil.rmtree(target, ignore_errors=True)
        raise ValueError(f"書き込みに失敗した (作りかけの {target} は消した): {exc}") from None
    return target


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="新しい marketplace のひな形を作る")
    parser.add_argument("dir", help="作るディレクトリ")
    parser.add_argument("--name", help="marketplace 名 (既定: dir の basename)")
    parser.add_argument("--owner", required=True, help="owner.name")
    parser.add_argument("--email", help="owner.email (省略可)")
    parser.add_argument("--description", required=True, help="metadata.description")
    parser.add_argument("--plugin", help="最初に作る plugin の名前 (省略すると plugins は空)")
    parser.add_argument("--type", dest="plugin_type", choices=new_plugin.TYPES, default="skill", help="最初の plugin の部品 (既定: skill)")
    parser.add_argument("--plugin-description", help="最初の plugin の説明 (既定: --description と同じ)")
    args = parser.parse_args(argv)

    target = Path(args.dir).resolve()
    try:
        create_marketplace(target, owner=args.owner, description=args.description, name=args.name, email=args.email)
    except ValueError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    print(f"marketplace を作った: {target}")

    if args.plugin:
        try:
            plugin_dir = new_plugin.create_plugin(
                target,
                args.plugin,
                description=args.plugin_description or args.description,
                plugin_type=args.plugin_type,
                author=args.owner,
            )
        except ValueError as exc:
            # marketplace だけ残すと、次に同じ名前で作り直せない。作ったものを消して止める
            shutil.rmtree(target, ignore_errors=True)
            print(f"ERROR: 最初の plugin を作れなかったので、marketplace も消した: {exc}", file=sys.stderr)
            return 1
        print(f"最初の plugin を作った: {plugin_dir} (type: {args.plugin_type})")

    print("次の手順:")
    if not args.plugin:
        print("  0. plugin が 0 個の間は validate が `Marketplace has no plugins defined` の warning を出す (new_plugin.py で足す)")
    print("  1. README.md と marketplace.json の説明を具体化する")
    print(f"  2. claude plugin validate {target}")
    print("  3. 必要なら git init して commit する")
    return 0


if __name__ == "__main__":
    sys.exit(main())
