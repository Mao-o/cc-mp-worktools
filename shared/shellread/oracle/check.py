"""比較器 (読み側): shellread の読みを、実シェルの記録と照合する。シェルは起動しない。

usage: python3 check.py [records.jsonl] [--show N]

確かめる性質 (どれも違反 0 件が合格):

  性質 1 (読み落としが無い): 起動されたコマンドは、木のどれかの単純コマンドに対応するか、
         読んでいない範囲の印の中にその名前がある
  性質 2 (静的の主張が正しい): 木が静的だと言ったコマンド語と同じ名前の起動は、どれかの単純コマンドの
         語の列と一致する
  性質 3 (実行されない文字列から起動が無い): 木が「実行されない」と言った文字列 (引用符の中・heredoc の
         本文・comment) にしか名前が無いコマンドは、起動されない

起動と単純コマンドの対応の規則:

- 単純コマンドの語の列を型にする。静的な語は起動の argv のちょうど 1 つの要素と一致し、
  静的に決まらない語は 0 個以上の要素に当たる。コマンド語は basename で比べる
- zsh でコマンド語の無いリダイレクトだけの単純コマンド (`< f`) は、何が起動されてもよい型にする
  (読みが `dynamic-command` の印を付けている)
- コマンドを起動する組み込みは、比較器が剥がす: `command`・`exec`、zsh の `noglob`・`nocorrect`・`-`。
  `builtin` は起動しない
- `eval` は、引数が全部静的なら空白でつないで読み直し、その単純コマンドも対応の相手にする。
  引数が静的に決まらない `eval` がある行は、対応しない起動を数えない (`eval-dynamic` として数える)
- どの型にも当たらない起動は、その名前が「読んでいない範囲」の印の中に現れていれば、印が説明した起動
  として数える (違反ではない)。現れていなければ違反で、上の性質 3 → 2 → 1 の順に分類する

照合が甘くなる箇所 (数えて出す。違反を隠しうるので、件数が増えたら中身を見る):

- コマンド語が静的に決まらない単純コマンドの型は、先頭がどの名前の起動にも当たる
- 引数が静的に決まらない `eval` のある行は、対応しない起動を全部許す
- 印が説明したかどうかは名前で見るので、印の範囲に同じ名前があれば、別の場所の同名の起動も許す
- 値がコードとして評価される形 (zsh の `${(e)x}`、変数の値に添字の置換を入れた算術) は、コーパスに入れていない

違反 0 件は、全部の行に印を付ければ満たせてしまう。そこで、印の付き方も数えて出す (理由ごとの行数、
印が 1 つも無い行の割合、印が説明した起動の数) ほか、特別な文法の無い行に印が無いこと
(`plain_marked`) も合格の条件にする。

補助の性質 4 (参考): 条件の付かない位置にある静的な単純コマンドは、起動されている。
木が実際には走らないコマンドを持つこと (読みすぎ) を見つけるためのもので、合格の条件には入れない
(条件で走らないことは文法では決まらない)。
"""
from __future__ import annotations

import os
import re
import sys
from collections import Counter

HERE = os.path.dirname(os.path.abspath(__file__))
for _p in (HERE, os.path.dirname(HERE)):
    if _p not in sys.path:
        sys.path.insert(0, _p)
import corpus  # noqa: E402
import records  # noqa: E402
import shellread as sr  # noqa: E402

DIALECT = {"bash": sr.BASH32, "zsh": sr.ZSH}
# 記録の中の一時ディレクトリ (`<W>`) を、読むときに置き換える文字列。シェルの特別な文字を含まない
WORLD = "/W"
MODIFIERS = {"bash": {"command": "-p", "exec": "-cl"}, "zsh": {"command": "-p", "exec": "-cl", "noglob": "",
                                                               "nocorrect": "", "-": ""}}
# 性質 4 で「起動されるはず」と言ってよいコマンド語 (シェルの組み込みと重ならない名前だけ)
EXTERNAL_RE = re.compile(r"q[a-z]{1,2}|aws|gcloud|kubectl|firebase|gh")
# 後ろのコマンドを走らせないことがある組み込み (性質 4 では、これを含む行を見ない)
FLOW_BUILTINS = frozenset({"exit", "return", "break", "continue", "exec", "set", "eval", "source", ".", "read",
                           "cd", "pushd", "popd", "false", "test", "[", "unset", "local", "readonly", "wait"})
GUARDS = frozenset({"&&", "||", "!", "if", "for", "while", "until", "case", "select", "function"})
PLAIN_RE = re.compile(r"[A-Za-z0-9_ ./:,@%+=-]+")
PLAIN_SEP_RE = re.compile(r" && | \|\| |; | \| |\n")
RESERVED = frozenset({"if", "then", "elif", "else", "fi", "for", "in", "do", "done", "while", "until", "case",
                      "esac", "select", "function", "time", "repeat", "foreach", "end", "coproc", "alias"})


# --- 木をたどる ---------------------------------------------------------------------------------

def _parts(part, out):
    out.append(part)
    for child in part.parts:
        _parts(child, out)
    if part.body is not None:
        _list_parts(part.body, out)


def _word_parts(word, out):
    for part in word.parts:
        _parts(part, out)


def _redirect_parts(redirects, out, heredocs):
    for r in redirects:
        if r.heredoc is not None:
            heredocs.append(r.heredoc)
            for part in r.heredoc.parts:
                _parts(part, out)
        elif r.target is not None:
            _word_parts(r.target, out)


def _list_parts(lst, out, heredocs=None):
    if heredocs is None:
        heredocs = out.heredocs
    for item in lst.items:
        for p in (item.first,) + tuple(x[1] for x in item.rest):
            for c in p.commands:
                if isinstance(c, sr.Simple):
                    for a in c.assignments:
                        if a.value is not None:
                            _word_parts(a.value, out)
                        for w in a.elements:
                            _word_parts(w, out)
                    for w in c.words:
                        _word_parts(w, out)
                else:
                    for w in c.words:
                        _word_parts(w, out)
                    for body in c.body:
                        _list_parts(body, out, heredocs)
                _redirect_parts(c.redirects, out, heredocs)


class _Parts(list):
    def __init__(self):
        super().__init__()
        self.heredocs = []


def all_parts(reading):
    """(木に現れる全部の部品, 全部の heredoc)。置換の中も含む。"""
    out = _Parts()
    _list_parts(reading.tree, out)
    return out, out.heredocs


def nonexec_spans(reading):
    """木が「実行されない」と言っている範囲: 引用符の中の静的な文字列・heredoc の本文・comment。"""
    parts, heredocs = all_parts(reading)
    spans = [(c.start, c.end) for c in reading.comments]
    spans += [(p.span.start, p.span.end) for p in parts if p.kind in ("squote", "dquote", "ansi_c")]
    holes = []
    for h in heredocs:
        spans.append((h.body.start, h.body.end))
        holes += [(p.span.start, p.span.end) for p in h.parts]
    return spans, holes


# --- 型 (単純コマンド → 起動の型) -----------------------------------------------------------------

def _strip_modifiers(values, shell):
    """`command`・`exec` などを剥がした語の列。起動しない形なら None。"""
    mods = MODIFIERS[shell]
    for _ in range(8):
        if not values or values[0] is None:
            return values
        head = values[0]
        if head == "builtin":
            # `builtin command qa` は組み込みの command を通して起動する。ほかの組み込みは起動しない
            if len(values) > 1 and values[1] in mods:
                values = values[1:]
                continue
            return None
        if head not in mods:
            return values
        values = values[1:]
        flags = mods[head]
        while values and values[0] is not None and values[0].startswith("-") and len(values[0]) > 1:
            opt = values[0]
            if head == "command" and opt in ("-v", "-V"):
                return None
            if head == "exec" and opt == "-a":
                values = values[2:]
                continue
            if not all(ch in flags for ch in opt[1:]):
                break
            values = values[1:]
    return values


def patterns(reading, shell, depth=0):
    """(型の列, eval の中身が決まらなかったか)。型 = (静的な値 | None, ...)。"""
    out = []
    dynamic_eval = False
    wild = {(m.span.start, m.span.end) for m in reading.marks if m.reason == sr.DYNAMIC_COMMAND}
    for v in sr.walk(reading):
        s = v.simple
        values = [w.value for w in s.words]
        if not values:
            if (s.span.start, s.span.end) in wild:
                out.append((None,))
            continue
        values = _strip_modifiers(values, shell)
        if not values:
            continue
        if values[0] == "eval":
            args = values[1:]
            if any(a is None for a in args) or depth >= 3:
                dynamic_eval = True
            elif args:
                inner = sr.read(" ".join(args), DIALECT[shell])
                sub, dyn = patterns(inner, shell, depth + 1)
                out.extend(sub)
                if dyn or inner.unread:
                    dynamic_eval = True
            continue
        out.append(tuple(values))
    return out, dynamic_eval


def matches(pattern, name, argv):
    """起動 (名前, argv) が型に当たるか。None の語は 0 個以上の要素に当たる。"""
    head = pattern[0]
    if head is not None:
        if "/" in head or head != name:
            return False
        pat = pattern[1:]
        seq = argv
    else:
        pat = pattern
        seq = [name] + list(argv)
    # 並びの照合 (None = 任意個)
    np, ns = len(pat), len(seq)
    reach = {0}
    for k in range(np):
        nxt = set()
        if pat[k] is None:
            lo = min(reach) if reach else ns + 1
            nxt.update(range(lo, ns + 1))
        else:
            for j in reach:
                if j < ns and seq[j] == pat[k]:
                    nxt.add(j + 1)
        reach = nxt
        if not reach:
            return False
    return ns in reach


def _occurrences(cmd, name):
    return [m.start() for m in re.finditer(r"(?<![A-Za-z0-9_-])" + re.escape(name) + r"(?![A-Za-z0-9_-])", cmd)]


def _inside(pos, spans):
    return any(a <= pos < b for a, b in spans)


# --- 1 行の検査 ---------------------------------------------------------------------------------

def check_row(cmd, shell, result, reading=None):
    """1 行・1 シェルの検査。{"violations": [(性質, 起動)], "excused": [(理由, 起動)], "matched": n, ...}。"""
    if reading is None:
        reading = sr.read(cmd, DIALECT[shell])
    pats, dynamic_eval = patterns(reading, shell)
    unread = [(m.span.start, m.span.end, m.reason) for m in reading.unread]
    nonexec, holes = nonexec_spans(reading)
    static_heads = {p[0] for p in pats if p[0] is not None}
    violations, excused = [], []
    matched = wild = 0
    joined = "\\\n" in cmd
    for name, argv, _cwd, _env in result["runs"]:
        argv = [a.replace("<W>", WORLD) for a in argv]
        hit = [p for p in pats if matches(p, name, argv)]
        if hit:
            matched += 1
            wild += all(p[0] is None for p in hit)
            continue
        occ = _occurrences(cmd, name)
        # 名前が行の継続で割れて書かれていることがある (`q\<改行>a`)。印の範囲は、継続を取り除いた文字列でも探す
        why = next((r for a, b, r in unread if any(a <= o < b for o in occ)
                    or (joined and _occurrences(cmd[a:b].replace("\\\n", ""), name))), None)
        if why is None and shell == "zsh" and name in ("cat", "more") and not argv:
            # zsh はコマンド語の無いリダイレクトで NULLCMD (cat・more) を起動する。名前は文字列に現れないので、
            # 読んでいない範囲にリダイレクトの記号があれば、その印が説明したものとして数える
            why = next((r for a, b, r in unread if "<" in cmd[a:b] or ">" in cmd[a:b]), None)
        if why is not None:
            excused.append((why, name, argv))
            continue
        if dynamic_eval:
            excused.append(("eval-dynamic", name, argv))
            continue
        if occ and all(_inside(o, nonexec) and not _inside(o, holes) for o in occ):
            prop = 3
        elif name in static_heads:
            prop = 2
        else:
            prop = 1
        violations.append((prop, name, argv))
    extra = _extra(reading, shell, result, pats)
    unchecked = []
    if "${" in reading.source:
        # `${x:-$(cmd)}` などの中の置換は、変数の値しだいで走らない (文法では決まらない)。この行の指摘は
        # 性質 4 に数えず、件数だけを報告に出す (値に関係しない読みすぎも混ざる)
        extra, unchecked = [], extra
    return {"violations": violations, "excused": excused, "matched": matched, "wild": wild,
            "dynamic_eval": dynamic_eval, "reading": reading,
            "patterns": pats, "extra": extra, "extra_unchecked": unchecked}


def _extra(reading, shell, result, pats):
    """補助の性質 4: 条件の付かない位置の静的な単純コマンドのうち、起動されなかったもの。"""
    if result["syn"] or result["err"] or result["rc"] != 0 or reading.marks:
        return []   # シェルが何か文句を言った行は、後ろのコマンドを走らせていないことがある
    visits = sr.walk(reading)
    heads = {v.simple.words[0].value for v in visits if v.simple.words}
    if heads & FLOW_BUILTINS or any(m in heads for m in MODIFIERS[shell]):
        return []
    runs = [(name, [a.replace("<W>", WORLD) for a in argv]) for name, argv, _c, _e in result["runs"]]
    out = []
    for v in visits:
        s = v.simple
        if not s.words or v.andor_op is not None or v.negated or GUARDS & set(v.path):
            continue
        values = tuple(w.value for w in s.words)
        if any(x is None for x in values) or not EXTERNAL_RE.fullmatch(values[0]):
            continue
        if not any(matches(values, name, argv) for name, argv in runs):
            out.append(values)
    return out


def is_plain(cmd):
    """特別な文法の無い行か (語と、`&&` `||` `;` `|` 改行だけ)。"""
    segments = PLAIN_SEP_RE.split(cmd)
    if not all(seg.strip() and PLAIN_RE.fullmatch(seg) for seg in segments):
        return False
    words = " ".join(segments).split()
    if RESERVED & set(words):
        return False
    # 行頭の代入・`~`・`=` で始まる語 (zsh の展開) は「特別な文法」に入れる
    return not any("=" in w or w.startswith("~") for w in words)


# --- 全体 ---------------------------------------------------------------------------------------

def run(rows, results):
    """全部の行を検査して、集計を返す。"""
    summary = {
        "rows": len(rows), "refused": 0, "timeout": Counter(), "checked": Counter(), "launches": Counter(),
        "matched": Counter(), "excused": Counter(), "violations": [], "extra": [], "plain_marked": [],
        "marks": Counter(), "unmarked": Counter(), "unread_rows": Counter(), "syntax": Counter(),
        "plain_rows": 0, "wild": Counter(), "eval_rows": Counter(), "extra_unchecked": Counter(),
    }
    for row in rows:
        res = results.get(row["id"])
        if res is None or "refuse" in res:
            summary["refused"] += 1
            continue
        cmd = row["cmd"].replace("{W}", WORLD)
        plain = is_plain(cmd)
        summary["plain_rows"] += plain
        for shell in records.SHELL_KEYS:
            result = res[shell]
            if not isinstance(result, dict):
                summary["timeout"][shell] += 1
                continue
            got = check_row(cmd, shell, result)
            reading = got["reading"]
            summary["checked"][shell] += 1
            summary["launches"][shell] += len(result["runs"])
            summary["matched"][shell] += got["matched"]
            summary["wild"][shell] += got["wild"]
            summary["eval_rows"][shell] += got["dynamic_eval"]
            for why, name, argv in got["excused"]:
                summary["excused"][(shell, why)] += 1
            for prop, name, argv in got["violations"]:
                summary["violations"].append((prop, shell, row["id"], cmd, name, argv))
            summary["extra_unchecked"][shell] += bool(got["extra_unchecked"])
            for values in got["extra"]:
                summary["extra"].append((shell, row["id"], cmd, values))
            reasons = {m.reason for m in reading.marks}
            for r in reasons:
                summary["marks"][(shell, r)] += 1
            if not reasons:
                summary["unmarked"][shell] += 1
            if reading.unread:
                summary["unread_rows"][shell] += 1
            stopped = bool(reasons & {sr.UNPARSED, sr.UNCLOSED_CONSTRUCT, sr.UNCLOSED_QUOTE, sr.TOO_DEEP})
            summary["syntax"][(shell, "読み=止まる" if stopped else "読み=通る",
                               "シェル=構文エラー" if result["syn"] else "シェル=通る")] += 1
            if plain and reading.marks:
                summary["plain_marked"].append((shell, row["id"], cmd))
    return summary


def report(summary, show=20):
    lines = [f"行数 {summary['rows']} (走らせなかった行 {summary['refused']}、特別な文法の無い行 {summary['plain_rows']})"]
    for shell in records.SHELL_KEYS:
        n = summary["checked"][shell]
        lines.append(
            f"{shell}: 検査 {n} 行 / timeout {summary['timeout'][shell]} / 起動 {summary['launches'][shell]} 件 "
            f"(木が対応 {summary['matched'][shell]}) / 印の無い行 {summary['unmarked'][shell]} "
            f"({100 * summary['unmarked'][shell] / max(n, 1):.1f}%) / 読んでいない範囲のある行 "
            f"{summary['unread_rows'][shell]} ({100 * summary['unread_rows'][shell] / max(n, 1):.1f}%)")
    lines.append("印が説明した起動 (シェル, 理由): " + ", ".join(
        f"{s}/{w}={n}" for (s, w), n in sorted(summary["excused"].items())) or "なし")
    lines.append("照合が甘くなる箇所 (参考): 動的なコマンド語の型にしか当たらなかった起動 " + ", ".join(
        f"{s}={summary['wild'][s]}" for s in records.SHELL_KEYS) + " / 中身の決まらない eval のある行 " + ", ".join(
        f"{s}={summary['eval_rows'][s]}" for s in records.SHELL_KEYS)
        + " / 性質 4 を見ていない `${` の行のうち、走ると読んだが起動されなかったものがある行 " + ", ".join(
        f"{s}={summary['extra_unchecked'][s]}" for s in records.SHELL_KEYS))
    lines.append("印のある行数 (シェル, 理由): " + ", ".join(
        f"{s}/{r}={n}" for (s, r), n in sorted(summary["marks"].items())))
    lines.append("読みが止まったか × シェルが構文エラーを出したか: " + ", ".join(
        f"{s}/{a}/{b}={n}" for (s, a, b), n in sorted(summary["syntax"].items())))
    by_prop = Counter(v[0] for v in summary["violations"])
    lines.append(f"違反: 性質 1 = {by_prop[1]} / 性質 2 = {by_prop[2]} / 性質 3 = {by_prop[3]} / "
                 f"特別な文法の無い行の印 = {len(summary['plain_marked'])}")
    for prop, shell, rid, cmd, name, argv in summary["violations"][:show]:
        lines.append(f"  性質 {prop} {shell} {rid}: {cmd!r} → {name} {argv}")
    for shell, rid, cmd in summary["plain_marked"][:show]:
        lines.append(f"  印 {shell} {rid}: {cmd!r}")
    lines.append(f"補助の性質 4 (走ると読んだが起動されなかった): {len(summary['extra'])} 件")
    for shell, rid, cmd, values in summary["extra"][:show]:
        lines.append(f"  {shell} {rid}: {cmd!r} → {list(values)}")
    return "\n".join(lines)


def passed(summary) -> bool:
    return not summary["violations"] and not summary["plain_marked"]


def main(argv):
    show = 20
    if "--show" in argv:
        k = argv.index("--show")
        show = int(argv[k + 1])
        argv = argv[:k] + argv[k + 2:]
    path = argv[0] if argv else records.PATH
    meta, results = records.load(path)
    rows = corpus.rows()
    if meta.get("corpus_sha256") != corpus.digest(rows):
        print("記録が、いまのコーパスのものではない (shellside.py record で作り直す)", file=sys.stderr)
        return 2
    summary = run(rows, results)
    print(f"記録: bash {meta.get('bash')} / zsh {meta.get('zsh')} / {meta.get('rows')} 行")
    print(report(summary, show))
    return 0 if passed(summary) else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
