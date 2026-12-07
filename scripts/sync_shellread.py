#!/usr/bin/env python3
"""shellread の正本 (shared/shellread/shellread/) を、各 plugin のコピーへ配り直す。

usage:
  python3 scripts/sync_shellread.py                 いまあるコピーを全部、正本と同じ中身に作り直す
  python3 scripts/sync_shellread.py --add <dir>     <dir>/_vendor/shellread/ にコピーを新しく置く
                                                    (<dir> は plugin の hook のディレクトリ。
                                                     例: plugins/<plugin>/hooks/<hook>)

plugin は install のときに自分のディレクトリだけが cache へコピーされるので、plugin の外にある正本を
実行時に参照できない。そこで、正本と同じ中身のコピーを hook のディレクトリの下 (`_vendor/shellread/`) に
置き、hook からは `from _vendor import shellread` で読む。

コピーは手で編集しない。正本を変えたら、このスクリプトで全部のコピーを作り直し、コピーを持つ plugin の
version を上げる (version を上げないと利用者に届かない)。コピーが正本と同じかは
scripts/check_shellread_sync.py が確かめる (CI の validate と `make validate`)。

標準ライブラリだけを使う。
"""
from __future__ import annotations

import os
import shutil
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CANONICAL = ("shared", "shellread", "shellread")
VENDOR_DIR = "_vendor"
PACKAGE = "shellread"
VENDOR_INIT = '''"""ほかの場所にある正本から配られたコピーを置くディレクトリ。

この下のファイルは手で編集しない。正本は repo の shared/ にあり、scripts/sync_shellread.py が作り直す。
"""
'''


def canonical_dir(root: str = ROOT) -> str:
    return os.path.join(root, *CANONICAL)


def package_files(directory: str) -> dict[str, bytes]:
    """{ディレクトリからの相対パス (`/` 区切り): 中身}。`__pycache__` と `.pyc` は数えない。"""
    out: dict[str, bytes] = {}
    for d, dirs, fnames in os.walk(directory):
        dirs[:] = sorted(x for x in dirs if x != "__pycache__")
        for fn in sorted(fnames):
            if fn.endswith(".pyc"):
                continue
            path = os.path.join(d, fn)
            with open(path, "rb") as f:
                out[os.path.relpath(path, directory).replace(os.sep, "/")] = f.read()
    return out


def copies(root: str = ROOT) -> list[str]:
    """いまあるコピーのディレクトリ。plugins/ の下の、どの深さの `_vendor/shellread` も数える。

    足すときの置き場は plugins/<plugin>/hooks/<hook>/_vendor/shellread だけだが、ほかの深さに置かれた
    コピーも、正本とずれたまま検査を通さない。
    """
    out = []
    plugins = os.path.join(root, "plugins")
    for d, dirs, _files in os.walk(plugins):
        dirs[:] = sorted(x for x in dirs if x != "__pycache__")
        if os.path.basename(d) == VENDOR_DIR and PACKAGE in dirs:
            out.append(os.path.join(d, PACKAGE))
            dirs.remove(PACKAGE)
    return sorted(out)


def differences(copy: str, canonical: dict[str, bytes]) -> list[str]:
    """コピーが正本と違う点の一覧 (空なら同じ)。symlink は、中身が同じでも違いとして数える。"""
    if os.path.islink(copy):
        return ["symlink になっている (コピーは実体のディレクトリにする)"]
    have = package_files(copy)
    out = [f"symlink: {name}" for name in sorted(have) if os.path.islink(os.path.join(copy, *name.split("/")))]
    out += [f"無い: {name}" for name in sorted(set(canonical) - set(have))]
    out += [f"余分: {name}" for name in sorted(set(have) - set(canonical))]
    out += [f"中身が違う: {name}" for name in sorted(set(have) & set(canonical)) if have[name] != canonical[name]]
    return out


def write_copy(copy: str, canonical: dict[str, bytes]) -> None:
    """コピーを正本と同じ中身に作り直す (余分なファイルは消す)。"""
    if os.path.islink(copy):
        os.unlink(copy)
    elif os.path.isdir(copy):
        shutil.rmtree(copy)
    for name, data in canonical.items():
        path = os.path.join(copy, *name.split("/"))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as f:
            f.write(data)
    init = os.path.join(os.path.dirname(copy), "__init__.py")
    if not os.path.exists(init):
        with open(init, "w", encoding="utf-8", newline="\n") as f:
            f.write(VENDOR_INIT)


def main(argv: list[str], root: str = ROOT) -> int:
    add = None
    if argv[:1] == ["--add"] and len(argv) == 2:
        add = argv[1]
    elif argv:
        print(__doc__, file=sys.stderr)
        return 2
    canonical = package_files(canonical_dir(root))
    if "__init__.py" not in canonical:
        print(f"正本が見つからない: {'/'.join(CANONICAL)}", file=sys.stderr)
        return 1
    targets = copies(root)
    if add is not None:
        # symlink をたどった先で確かめる (plugin の外を指す symlink の先へ書かない)
        hook_dir = os.path.realpath(os.path.join(root, add) if not os.path.isabs(add) else add)
        try:
            inside = os.path.relpath(hook_dir, os.path.realpath(os.path.join(root, "plugins")))
        except ValueError:  # Windows で別のドライブ
            inside = ".."
        inside = inside.replace(os.sep, "/").split("/")
        if not os.path.isdir(hook_dir) or len(inside) != 3 or inside[0] == ".." or inside[1] != "hooks":
            print(f"hook のディレクトリではない (plugins/<plugin>/hooks/<hook>): {add}", file=sys.stderr)
            return 1
        new = os.path.join(hook_dir, VENDOR_DIR, PACKAGE)
        if new not in targets:
            targets.append(new)
    for copy in targets:
        changed = not os.path.isdir(copy) or bool(differences(copy, canonical))
        if changed:
            write_copy(copy, canonical)
        print(f"{'作り直した' if changed else '同じ'}: {os.path.relpath(copy, root).replace(os.sep, '/')}")
    if not targets:
        print("コピーはまだ無い (--add <hook のディレクトリ> で置く)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
