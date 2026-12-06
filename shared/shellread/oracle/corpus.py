"""比較器のコーパス。どの行も機械的に作る (偽のコマンドだけを起動する行)。

    rows()         -> [{"id", "origin", "cmd", "launch", "shellvars"}, ...]
    world_files()  -> {一時ディレクトリからの相対パス: 中身}

由来 (origin):

- grid: 文法の要素 (字句・heredoc・リダイレクト・代入・構造) × 区切り × 相手のコマンド、入れ物への埋め込み、
  読み違えやすい要素どうしの組
- seed: 複数の plugin で別々に見つかった食い違いの型 (heredoc・代入の形・comment・先頭のリダイレクト・
  `$'…'`・wrapper・`builtin` と `command`・cd の位置・export の効果・動的な値・方言差) を種にした行
- cag: cloud-account-guard の比較器の生成器が作る行の写し (cag_rows.jsonl)。写しにしてあるのは、
  その plugin が自分の生成器を変えても、ここの記録と食い違わないようにするため

コマンド語は `q` で始まる名前にしてある (シェルの組み込みと重ならない)。`{W}` は一時ディレクトリに置き換わる。
"""
from __future__ import annotations

import hashlib
import itertools
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))

# 文法の要素。1 つずつが、単独で走らせられるコマンド
LEXICAL = [
    "qa x",
    "qa 'a;b' \"c && d\" e\\;f",
    "qa \"x $(qb y) z\"",
    "qa $(qb; qc)",
    "qa `qb|qc`",
    "qa \"$(qb \"n m\")\" w",
    "qa a # c; qz",
    "qa a#b",
    "qa '#' x",
    "qa $'a\\'b;c' d",
    "qa $\"x y\"",
    "qa ${X:-a;b}",
    "qa ${X:-$(qb)}",
    "qa \"${X:-a b}\" ${#X}",
    "qa $((1<<2))",
    "qa $[1+2]",
    "qa a\\\nb",
    "qa \\\n b",
    "qa {a,b} {c} x{1..2}",
    "qa * ? f*",
    "qa ~ a~b",
    "qa [ab] [",
    "qa <(qb) >(qc)",
    "qa =qb =",
    "qa a\\ b 'c'\"d\"e \\q",
    "'qa' x",
    "\"qa\" x",
    "\\qa x",
    "q\\a x",
    "qa $X \"$X\" ${X}y",
    "$X y",
    "qa \"a\nb\" 'c\nd'",
    "qa \"a\\\"b\" \"a\\$b\" \"a\\\\b\" \"a\\cb\"",
    "qa $ $; qb \"$\" x$",
]
HEREDOC = [
    "qa <<EOF\nqx; qy\nEOF",
    "qa <<'EOF'\n$(qx) && qy\nEOF",
    "qa <<-EOF\n\tqx\n\tEOF",
    "qa <<EOF\n$(qx) `qy` $X\nEOF",
    "qa <<\"E F\"\nqx\nE F",
    "qa <<\\EOF\n$(qx)\nEOF",
    "qa <<A; qb <<B\nqx\nA\nqy\nB",
    "qa <<EOF | qb\nqx\nEOF",
    "qa <<<'a;b' <<< \"c d\"",
    "qa $(qb <<EOF\nqx\nEOF\n) y",
    "qa <<EOF\nqx",
]
REDIRECT = [
    "qa >f 2>&1",
    "qa &>f x",
    "qa >|f x",
    ">f qa x",
    "qa 2>f x",
    "qa <f x >>f",
    "qa 3>&1 x 1>&2",
    "qa >&f x",
    "qa > f x y",
    "qa <> f",
    "qa 10>f x",
]
ASSIGN = [
    "X=1 qa",
    "X=$(qb) qa",
    "X=1 Y='2 3' qa x",
    "X+=a qa",
    "X=(a b) qa",
    "X=1; qa",
    "export X=1; qa",
    "X= qa",
    "X=a=b qa c=d",
    "A[1]=x qa",
    "X=\"a b\" Y=$X qa",
]
STRUCTURE = [
    "(qa)",
    "{ qa; }",
    "( qa; qb ) | qc",
    "if qa; then qb; fi",
    "if qa; then qb; else qc; fi",
    "for i in 1 2; do qa $i; done",
    "while qa; do qb; break; done",
    "case x in x) qa;; y) qb;; esac",
    "qf() { qa; }; qf",
    "! qa",
    "time qa",
    "[[ -n x ]] && qa",
    "((1)) && qa",
    "( (qa) )",
    "{ qa; } >f",
    "if qa; then qb; fi >f",
]
BUILTIN = [
    "command qa x",
    "eval 'qa x; qb'",
    "eval qa \"x y\"",
    "builtin echo x",
]
UNCLOSED = [
    "qa 'unclosed",
    "qa \"unclosed",
    "qa $(qb",
    "(qa",
    "{ qa",
    "qa `qb",
    "qa ${X",
    "if qa; then qb",
]
DIALECT = [
    "qa |& qb",
    "qa &>> f",
    "{ qa }",
    "qa; ; qb",
    "qa }",
    "time -p qa",
    "! time qa",
    "{qa,qb} x",
    "qa {fd}>f",
    "qf() qa x; qf",
    "for x (a b) qa $x",
    "repeat 2 qa",
    "qa =(qb)",
    "qa ((1+2))",
    "() { qa; }",
    "case x in x) qa ;& y) qb ;; esac",
    "qa $(case x in x) qb;; esac)",
]
ATOMS = LEXICAL + HEREDOC + REDIRECT + ASSIGN + STRUCTURE + BUILTIN + UNCLOSED + DIALECT
SEPARATORS = [" && ", " || ", "; ", " | ", " & ", "\n", " |& "]
PARTNERS = ["qm", "qn -P x", "qo \"a b\""]
# 入れ物への埋め込み ({A} が要素)
WRAPS = ["( {A} )", "{{ {A}\n}}", "qw $({A})", "qw \"$({A})\"", "if qm; then {A}\nfi", "qm && {{ {A}\n}} || qn",
         "{A} # tail; qz", "qw `{A}`"]
# 読み違えやすい要素どうしを改行と `;` でつなぐ
TRICKY = [a for a in ATOMS if any(k in a for k in ("<<", "#", "'", "\"", "$(", "`", "\\\n"))]

SEEDS = [
    # heredoc の本文と区切り
    "qa <<EOF && qb\nqx; qy\nEOF",
    "qa <<EOF ; qb\nqx\nEOF\nqc",
    "qa <<EOF\nqx\nEOF\nqb <<EOF\nqy\nEOF",
    "qa <<EOF\n EOF\nqx\nEOF",
    "qa <<E\"O\"F\n$(qx)\nEOF",
    "qa <<EOF #c\nqx\nEOF",
    "qa <<EOF)\nqx\nEOF)",
    "(qa <<EOF\nqx\nEOF\n)",
    "qa \"$(qb <<EOF\nqx\nEOF\n)\"",
    "qa <<EOF\\\nqx\nEOF",
    "qa << EOF\nqx\nEOF",
    "qa <<-EOF\n\tqx\nEOF\nqb",
    # 代入の形
    "X+=1 Y[0]=2 qa",
    "X=$(qb; qc) qa",
    "X=`qb` qa",
    "X=\"$(qb)\" Y='$(qc)' qa",
    "X=1 Y=2; qa",
    "X=a:~/b qa",
    "X=~ qa",
    "1X=2 qa",
    "X=1 >f qa",
    ">f X=1 qa",
    "qa X=1",
    "export X=1 Y=$(qb); qa",
    "declare -a X=(a b); qa",
    "local X=1; qa",
    "readonly X=1; qa",
    # comment の #
    "qa #x\nqb",
    "qa a#b #c\nqb",
    "qa;#c\nqb",
    "qa&&#c\nqb",
    "(#c\nqa)",
    "qa $(#c\nqb)",
    "qa \"a # b\" 'c # d' e\\ #f g",
    "#qa\nqb",
    "qa `qb # c` x",
    "qa $(qb # c)\nqc) x",
    "qa # it's\nqb",
    # 先頭のリダイレクト・括弧で始まる段
    ">f qa",
    "2>f >f qa x",
    "<f qa",
    "(qa) >f",
    "(qa; qb) && qc",
    "((qa) )",
    "( qa ) | ( qb )",
    "> f",
    "< f",
    # $'…' の中の \'
    "qa $'\\'' x",
    "qa $'a\\\\' x",
    "qa $'\\n' $'a\\tb'",
    "qa \"$'x'\" y",
    "qa $'\\x41' $'a\\qb'",
    # wrapper
    "sudo -u root qa x",
    "env X=1 qa x",
    "env -i qa",
    "nohup qa x &",
    "xargs qa <f",
    "nice -n 5 qa",
    "watch 'qa x'",
    "sh -c 'qa x; qb'",
    "bash -c \"qa x\"",
    "time qa x",
    "command -p qa x",
    "command -v qa",
    # builtin・command の前置き
    "builtin cd d; qa",
    "command cd d && qa",
    "builtin command qa",
    "exec qa x; qb",
    "noglob qa *",
    "nocorrect qa",
    "- qa",
    # cd の位置
    "cd d && qa",
    "cd d; qa",
    "cd d\nqa",
    "(cd d && qa); qb",
    "cd d | qa",
    "cd nowhere || qa",
    "cd nowhere && qa; qb",
    "cd d & qa",
    "cd d && qa & qb",
    "{ cd d; }; qa",
    "cd d && qa ./g",
    "cd d; cd ..; qa",
    "cd \"d\" && qa",
    "cd $D && qa",
    "pushd d && qa; popd; qb",
    "qa $(cd d && qb)",
    "if cd d; then qa; fi; qb",
    "cd d || exit 1; qa",
    "true && cd d; qa",
    "false || cd d; qa",
    # export・env の効果
    "export X=1; qa",
    "export X=1 && qa",
    "X=1; export X; qa",
    "X=1 qa; qb",
    "export X; X=1 qa",
    "(export X=1); qa",
    "export X=1 | qa",
    "unset X; qa",
    "X=1 eval 'qa'",
    "set -a; X=1; set +a; qa",
    # 動的な値
    "qa $X",
    "qa --p=$X --q \"$X\"",
    "qa ${X:-d} ${Y:=e}",
    "$X qa",
    "${X}q qa",
    "qa `qb`",
    "qa $(qb) $(qc)",
    "qa *.none",
    "qa \"$@\" $*",
    "qa $(($X+1))",
    # 方言差
    "qa $V",
    "qa $V$V \"$V\"",
    "qa a{b,c}",
    "qa =qb",
    "qa a=~",
    "qa 'a'\\''b'",
    "qa x 12>f",
    "qa >!f",
    "qa \\",
    "qa ${X:-a b}",
    "qa \"${X:-'}'}\"",
    "X=1 if; qb",
    ";qa",
    "qa &;",
    "qa & ; qb",
]
SEED_VARS = {"V": "a b", "D": "d"}

# 記録を変えずに足した行 (行を消したり並べ替えたりすると id がずれるので、足すときは末尾に足す)


def _row(origin: str, n: int, cmd: str, shellvars=None) -> dict:
    return {"id": f"{origin}-{n}", "origin": origin, "cmd": cmd, "launch": {}, "shellvars": dict(shellvars or {})}


def grid() -> list[dict]:
    seen: dict[str, None] = {}
    for a, sep, b in itertools.product(ATOMS, SEPARATORS, PARTNERS):
        seen.setdefault(a + sep + b)
        seen.setdefault(b + sep + a)
    for wrap, a in itertools.product(WRAPS, ATOMS):
        if "`" in wrap and "`" in a:
            continue
        seen.setdefault(wrap.replace("{{", "{").replace("}}", "}").replace("{A}", a))
    for a, b in itertools.product(TRICKY, TRICKY):
        seen.setdefault(a + "\n" + b)
        seen.setdefault(a + "; " + b)
    for a in ATOMS:
        seen.setdefault(a)
    return [_row("grid", n, cmd) for n, cmd in enumerate(seen, 1)]


def seeds() -> list[dict]:
    return [_row("seed", n, cmd, SEED_VARS) for n, cmd in enumerate(dict.fromkeys(SEEDS), 1)]


def cag() -> list[dict]:
    path = os.path.join(HERE, "cag_rows.jsonl")
    if not os.path.exists(path):
        return []
    out = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            if line.strip():
                out.append(json.loads(line))
    return out


def rows() -> list[dict]:
    return grid() + seeds() + cag()


def world_files() -> dict[str, str]:
    files = {"project/f": "x\n", "project/d/g": "y\n"}
    path = os.path.join(HERE, "cag_world.json")
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            files.update(json.load(f))
    return files


def digest(all_rows: list[dict]) -> str:
    """コーパスの hash。記録ファイルが、いまのコーパスを走らせたものかを確かめるのに使う。"""
    h = hashlib.sha256()
    for r in all_rows:
        key = [r["id"], r["cmd"], r.get("launch") or {}, r.get("shellvars") or {}]
        h.update(json.dumps(key, ensure_ascii=True, sort_keys=True).encode("ascii"))
        h.update(b"\n")
    h.update(json.dumps(world_files(), ensure_ascii=True, sort_keys=True).encode("ascii"))
    return h.hexdigest()


if __name__ == "__main__":
    from collections import Counter
    rs = rows()
    print(len(rs), dict(Counter(r["origin"] for r in rs)), digest(rs)[:12])
