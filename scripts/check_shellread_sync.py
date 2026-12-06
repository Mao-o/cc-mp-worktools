#!/usr/bin/env python3
"""shellread のコピーが、正本 (shared/shellread/shellread/) とバイト単位で同じことを確かめる。

各 plugin は、正本と同じ中身のコピーを hook のディレクトリの下 (`_vendor/shellread/`) に持つ
(配り方は scripts/sync_shellread.py)。コピーの一部だけが古い・手で編集された・ファイルが増減した、の
どれかがあれば失敗する。直すときは `python3 scripts/sync_shellread.py` を走らせる。

コピーがまだ 1 つも無いときは、何も確かめずに成功する (移行の途中は、移し終えた plugin だけがコピーを持つ)。

標準ライブラリだけを使う。
"""
from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sync_shellread  # noqa: E402


def main(root: str = sync_shellread.ROOT) -> int:
    canonical = sync_shellread.package_files(sync_shellread.canonical_dir(root))
    if "__init__.py" not in canonical:
        print(f"ERROR: 正本が見つからない: {'/'.join(sync_shellread.CANONICAL)}", file=sys.stderr)
        return 1
    targets = sync_shellread.copies(root)
    bad = 0
    for copy in targets:
        rel = os.path.relpath(copy, root).replace(os.sep, "/")
        diffs = sync_shellread.differences(copy, canonical)
        init = os.path.join(os.path.dirname(copy), "__init__.py")
        if not os.path.exists(init):
            diffs.append("無い: ../__init__.py (`from _vendor import shellread` で読めない)")
        if diffs:
            bad += 1
            print(f"ERROR: {rel} が正本と違う", file=sys.stderr)
            for d in diffs:
                print(f"  {d}", file=sys.stderr)
        else:
            print(f"OK: {rel}")
    if bad:
        print("直し方: python3 scripts/sync_shellread.py (コピーは手で編集しない)", file=sys.stderr)
        return 1
    print(f"shellread のコピー {len(targets)} 個が正本と同じ ({len(canonical)} ファイル)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
