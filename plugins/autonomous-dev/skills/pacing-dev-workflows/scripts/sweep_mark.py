#!/usr/bin/env python3
"""Keep a local "reviewed up to here" mark for after-the-fact review.

The mark is a git ref (refs/dev-review/reviewed). It lives only in the local repository: it is not a
branch or a tag, is not pushed by default, and adds no tracked file.

usage:
  sweep_mark.py status [--repo DIR] [--head REV]   how many commits of HEAD are not reviewed yet
  sweep_mark.py set REV [--repo DIR]               move the mark (after a sweep, or to start from REV)

status always exits 0 and prints one summary line first, so it can be run after every merge.
"""
from __future__ import annotations

import argparse
import subprocess
import sys

REF = "refs/dev-review/reviewed"
DUE = 10   # commits not reviewed yet from which status says a sweep is due


def git(repo: str, *a: str) -> tuple[int, str]:
    p = subprocess.run(["git", "-C", repo, *a], capture_output=True, text=True)
    return p.returncode, (p.stdout if p.returncode == 0 else p.stderr).strip()


def is_option(rev: str) -> bool:
    """git に option として読まれる形 (空・`-` で始まる) か。"""
    return not rev or rev.startswith("-")


def status(repo: str, head: str) -> int:
    if is_option(head):
        print(f"--head の値が読めません: {head!r}")
        return 0
    code, _ = git(repo, "rev-parse", "--git-dir")
    if code != 0:
        print(f"{repo} は git のリポジトリではありません")
        return 0
    code, mark = git(repo, "rev-parse", "--verify", "--quiet", REF)
    if code != 0 or not mark:
        print(f"後追いレビューの印がありません。始める位置を決めて印を付けます: sweep_mark.py set <コミット> --repo {repo}")
        return 0
    code, tip = git(repo, "rev-parse", "--verify", "--quiet", f"{head}^{{commit}}")
    if code != 0:
        print(f"{head} が読めません: {tip}")
        return 0
    code, anc = git(repo, "merge-base", "--is-ancestor", mark, tip)
    if code != 0:
        print(f"印 {mark[:9]} が {head} の祖先ではありません (履歴を書き換えたか、別の枝)。印を付け直してください。")
        return 0
    code, n = git(repo, "rev-list", "--count", "--no-merges", f"{mark}..{tip}")
    if code != 0 or not n.isdigit():
        print(f"未レビューのコミットを数えられません: {n}")
        return 0
    count = int(n)
    due = "(後追いレビューを流す目安を超えています)" if count >= DUE else ""
    print(f"未レビューのコミット: {count} 件 {due}".rstrip())
    print(f"範囲: {mark[:9]}..{tip[:9]}  (base={mark} head={tip})")
    if count:
        _, files = git(repo, "diff", "--stat", f"{mark}..{tip}")
        print(files.splitlines()[-1] if files else "")
    return 0


def set_mark(repo: str, rev: str) -> int:
    if is_option(rev):
        print(f"{rev!r} はコミットとして読めません", file=sys.stderr)
        return 1
    code, full = git(repo, "rev-parse", "--verify", "--quiet", f"{rev}^{{commit}}")
    if code != 0 or not full:
        print(f"{rev} はコミットとして読めません", file=sys.stderr)
        return 1
    code, out = git(repo, "update-ref", REF, full)
    if code != 0:
        print(out, file=sys.stderr)
        return 1
    print(f"印を {full[:9]} に付けました ({REF})")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("status")
    s.add_argument("--repo", default=".")
    s.add_argument("--head", default="HEAD")
    m = sub.add_parser("set")
    m.add_argument("rev")
    m.add_argument("--repo", default=".")
    a = ap.parse_args()
    return status(a.repo, a.head) if a.cmd == "status" else set_mark(a.repo, a.rev)


if __name__ == "__main__":
    sys.exit(main())
