"""実シェルの記録ファイル (records.jsonl) の読み書き。

1 行目: {"meta": {"bash": 版, "zsh": 版, "corpus_sha256": コーパスの hash, "rows": 行数}}
2 行目から: 1 行 = コーパスの 1 行の結果
  {"id", "both": 結果}                 両方のシェルで同じ結果
  {"id", "bash": 結果, "zsh": 結果}
  {"id", "refuse": 理由}               走らせなかった行
結果: {"runs": [[名前, argv, 作業ディレクトリ, env の差], ...], "rc": 終了コード, "syn": 構文エラーを出したか,
       "err": 標準エラーに何か出したか} か "timeout"
作業ディレクトリは `.` が走らせた場所。env の差は、シェルに渡した env から増えた・変わった変数
(消えた変数は null)。一時ディレクトリのパスは `<W>` に置き換えてある。
"""
from __future__ import annotations

import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import corpus  # noqa: E402

PATH = os.path.join(HERE, "records.jsonl")
SHELL_KEYS = ("bash", "zsh")


def _compact(result):
    if not isinstance(result, dict):
        return result
    runs = []
    for name, argv, cwd, delta in result["runs"]:
        if cwd == "<W>/project":
            cwd = "."
        elif cwd.startswith("<W>/project/"):
            cwd = "./" + cwd[len("<W>/project/"):]
        runs.append([name, argv, cwd, delta])
    return {"runs": runs, "rc": result["rc"], "syn": result["syn"], "err": result["err"]}


def write(path: str, rows: list[dict], results: dict, versions: dict) -> None:
    meta = {"bash": versions.get("bash"), "zsh": versions.get("zsh"), "corpus_sha256": corpus.digest(rows),
            "rows": len(rows)}
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps({"meta": meta}, ensure_ascii=True, sort_keys=True) + "\n")
        for r in rows:
            res = results[r["id"]]
            if "refuse" in res:
                rec = {"id": r["id"], "refuse": res["refuse"]}
            else:
                b, z = _compact(res["bash"]), _compact(res["zsh"])
                rec = {"id": r["id"], "both": b} if b == z else {"id": r["id"], "bash": b, "zsh": z}
            f.write(json.dumps(rec, ensure_ascii=True, sort_keys=True, separators=(",", ":")) + "\n")


def load(path: str = PATH) -> tuple[dict, dict]:
    """(meta, {id: {"bash": 結果, "zsh": 結果} | {"refuse": 理由}}) を返す。"""
    meta: dict = {}
    out: dict = {}
    with open(path, encoding="utf-8") as f:
        for line in f:
            if not line.strip():
                continue
            rec = json.loads(line)
            if "meta" in rec:
                meta = rec["meta"]
            elif "refuse" in rec:
                out[rec["id"]] = {"refuse": rec["refuse"]}
            elif "both" in rec:
                out[rec["id"]] = {"bash": rec["both"], "zsh": rec["both"]}
            else:
                out[rec["id"]] = {k: rec[k] for k in SHELL_KEYS}
    return meta, out
