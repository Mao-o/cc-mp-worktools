"""cloud-account-guard の比較器の生成器が作る行と世界を、shellread のコーパスへ写す。

usage: python3 snapshot_cag.py <cloud-account-guard の hook のディレクトリ>
       (例: plugins/cloud-account-guard/hooks/cloud-account-guard)

書き出すもの:
  cag_rows.jsonl  行の写し。id は `cag-<生成器>-<番号>`
  cag_world.json  行が読む設定ファイルの写し ({一時ディレクトリからの相対パス: 中身})

写しにする理由: shellread の記録は、ここにある行を走らせた結果と対になっている。plugin の側が自分の
生成器を変えても、写しを取り直すまではコーパスも記録も変わらない。取り直したら、記録も作り直す
(`shellside.py record`)。

生成器のうち shellvars は、手元のシェルが持つ変数を数え上げて行を作るので、機械ごとに行が変わる。
写すのは、変数名を下の SHELLVARS に絞った行と、変数名に依らない行 (照合用の名前の側の書き方・対照) だけ。
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
SHELLVARS = ("SECONDS", "RANDOM", "LINENO", "HOME", "PATH", "IFS", "OPTIND", "PWD", "UID", "HISTSIZE", "PS1",
             "COLUMNS", "argv", "status", "path")


def main(argv):
    if len(argv) != 1:
        print(__doc__, file=sys.stderr)
        return 2
    pkg = os.path.abspath(argv[0])
    tests = os.path.join(pkg, "tests")
    sys.path.insert(0, tests)
    from oracle import corpus as cag_corpus  # noqa: E402
    from oracle import decl as cag_decl  # noqa: E402
    from oracle import world as cag_world  # noqa: E402

    with tempfile.TemporaryDirectory() as tmp:
        decl_path = os.path.join(tmp, "decl.json")
        out = subprocess.run([sys.executable, "-B", "-I", os.path.join(tests, "oracle", "decl.py"), pkg],
                             capture_output=True, text=True, timeout=120,
                             env={"PATH": "/usr/bin:/bin", "PYTHONDONTWRITEBYTECODE": "1"})
        if out.returncode != 0:
            print(out.stderr, file=sys.stderr)
            return 1
        with open(decl_path, "w", encoding="utf-8") as f:
            f.write(out.stdout)
        decl_map = cag_decl.load(decl_path)
        rows = []
        for name in ("lattice", "boundary", "ctxopt", "shellvars"):
            for r in cag_corpus.generate(name, decl_map if name == "ctxopt" else None):
                if name == "shellvars":
                    tag = r["tag"].split(":")
                    if tag[1] == "var" and tag[2] not in SHELLVARS:
                        continue
                rows.append({"id": "cag-" + r["id"], "origin": "cag", "cmd": r["cmd"],
                             "launch": r.get("launch") or {}, "shellvars": r.get("shellvars") or {}})
        w = os.path.realpath(os.path.join(tmp, "w"))
        cag_world.build(w)
        files = {}
        for d, _dirs, fnames in os.walk(w):
            for fn in fnames:
                p = os.path.join(d, fn)
                with open(p, encoding="utf-8") as f:
                    files[os.path.relpath(p, w).replace(os.sep, "/")] = f.read().replace(w, "{W}")
    with open(os.path.join(HERE, "cag_rows.jsonl"), "w", encoding="utf-8", newline="\n") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=True, sort_keys=True, separators=(",", ":")) + "\n")
    with open(os.path.join(HERE, "cag_world.json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump(dict(sorted(files.items())), f, ensure_ascii=True, indent=1)
        f.write("\n")
    print(f"{len(rows)} 行 / 世界のファイル {len(files)} 個")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
