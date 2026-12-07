"""比較器 (シェル側): コマンド 1 行を bash 3.2 と `zsh -f` で走らせ、起動されたコマンドを記録する。

usage:
  python3 shellside.py record <out.jsonl>     コーパス全体を走らせて記録ファイルを作り直す
  python3 shellside.py probe '<command>'      1 行だけ走らせて、起動を表示する (読みを書くときの確認用)

走らせるのは偽のコマンドだけ。PATH は偽のコマンドを置いたディレクトリ 1 つで、偽のコマンドは
自分の名前・作業ディレクトリ・argv・env を 1 ファイルに書いて exit 0 する (何も exec しない)。
コーパスの行に現れる名前らしい語のすべてに偽のコマンドを置くので、シェルが起動したものは、
引用符の中や heredoc の本文に書かれた語であっても記録に残る。

安全のための決まり:

- 作業ディレクトリ・HOME・リダイレクトの先は、一時ディレクトリの中に収める
- 一時ディレクトリの外の絶対パスを含む行と、`kill` などの組み込みを含む行は走らせない (`refuse`)
- 4 つの plugin のテストにある文字列は、ここへは渡さない (実行できない語を含む)

bash 3.2 と zsh が揃うのは macOS だけなので、この道具は CI では動かさない。CI は、ここで作った
記録ファイルと読みの照合だけを行う (`check.py`)。
"""
from __future__ import annotations

import fcntl
import json
import os
import re
import select
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))

LOG_VAR = "SHELLREAD_ORACLE_LOG"
FS, RS = "\x1f", "\x1e"
# 偽のコマンド。組み込みだけで書く (PATH には偽のコマンドしか無い)。env の全体だけ /usr/bin/env で出す
FAKE = f"""#!/bin/sh
f="${LOG_VAR}.$$"
while [ -e "$f" ]; do f="$f.x"; done
{{ printf '%s\\037%s\\037' "${{0##*/}}" "$(pwd -P)"
  for a in "$@"; do printf '%s\\036' "$a"; done
  printf '\\037'
  /usr/bin/env -0; }} > "$f"
exit 0
"""
BASH = "/bin/bash"
ZSH = "/bin/zsh" if os.access("/bin/zsh", os.X_OK) else (shutil.which("zsh") or "/bin/zsh")
SHELLS = {"bash": [BASH, "-c"], "zsh": [ZSH, "-f", "-c"]}
TIMEOUT = 10
KEEP_FD = 197  # シェルと子に継がせる pipe の書き込み側。背景の起動が書き終わるのを待つのに使う

# 記録に残さない env (シェルが勝手に付けるもの・道具のもの)
NOISE_ENV = {"_", "SHLVL", "PWD", "OLDPWD", "LOGNAME", "USER", LOG_VAR, "__CF_USER_TEXT_ENCODING", "TMPPREFIX",
             "TMPDIR"}
# 走らせた機械の値がそのまま出る env。値が機械のものと同じなら、記録には置き換えた文字列を書く
# (zsh は `USERNAME=…` の代入を受け付けず、ログイン名を export する。`UID`・`EUID` も同じ)
MACHINE_ENV = {"USERNAME": "<USER>", "UID": "<UID>", "EUID": "<UID>"}


def machine_values() -> dict[str, str]:
    out = {"UID": str(os.getuid()), "EUID": str(os.geteuid())}
    try:
        import pwd
        out["USERNAME"] = pwd.getpwuid(os.getuid()).pw_name
    except (ImportError, KeyError):
        pass
    return out


# 文字列に現れなくても置く名前 (zsh はコマンド語の無いリダイレクトで cat / more を起動する)
EXTRA_NAMES = ("cat", "more", "sh", "bash", "zsh", "env", "sudo", "xargs", "nohup", "nice")
NAME_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_-]*")
# 走らせない行: プロセスや端末に触る組み込み
REFUSE_RE = re.compile(r"(?<![\w-])(kill|killall|trap|ulimit|suspend|logout|bg|fg|disown|fc|bindkey|stty|zmodload|"
                       r"enable|limit|sched|vared|zle|ztcp|zsocket|zpty|coproc)(?![\w-])")
ABS_RE = re.compile(r"(?<![\w.<>/$})~`:*?\]-])/")
# zsh が `=(…)` で作る一時ファイルの名前 (末尾が乱数)
ZSH_TMP_RE = re.compile(r"(/tmp/zsh)[A-Za-z0-9]+")
# リダイレクトの先が、絶対パスか置換で始まる行 (置換が空になると絶対パスになる)
REDIR_ABS_RE = re.compile(r"[<>][&|!]?[ \t]*[\"']?(?:/|\$\(|`)")
SYNTAX_RE = re.compile(r"syntax error|parse error|unmatched|unexpected EOF|unexpected end of file")


def shell_versions():
    """{"bash": "3.2.57(1)-release", "zsh": "5.9"}。無いシェルは入らない。"""
    out = {}
    for name, argv, script in (("bash", [BASH, "-c"], 'printf %s "$BASH_VERSION"'),
                               ("zsh", [ZSH, "-f", "-c"], 'printf %s "$ZSH_VERSION"')):
        try:
            p = subprocess.run(argv + [script], capture_output=True, text=True, timeout=10,
                               env={"PATH": "/usr/bin:/bin"}, stdin=subprocess.DEVNULL)
        except (OSError, subprocess.TimeoutExpired):
            continue
        if p.returncode == 0 and p.stdout:
            out[name] = p.stdout
    return out


def shells_ready():
    """記録を作れる環境か (bash がちょうど 3.2 で、zsh がある)。"""
    v = shell_versions()
    return v.get("bash", "").startswith("3.2.") and "zsh" in v


def refuse(cmd, w):
    """走らせない理由を返す。走らせてよければ None。cmd は `{W}` を置き換えた後の文字列。"""
    m = REFUSE_RE.search(cmd)
    if m:
        return "builtin:" + m.group(1)
    for m in ABS_RE.finditer(cmd):
        rest = cmd[m.start():]
        if rest.startswith(w + "/") or rest == w or rest.startswith("/dev/null"):
            continue
        return "abs-path"
    for m in REDIR_ABS_RE.finditer(cmd):
        rest = cmd[m.end() - 1:]
        if rest.startswith(w + "/") or rest.startswith("/dev/null") or cmd[m.start():m.start() + 2] in ("<(", ">("):
            continue
        return "redirect-abs-path"
    return None


def vocabulary(texts):
    names = set(EXTRA_NAMES)
    for t in texts:
        names.update(NAME_RE.findall(t))
    return names


class World:
    """一時ディレクトリの中の、作業ディレクトリ・HOME・偽のコマンド・起動の記録の置き場。"""

    def __init__(self, root, names, files=None):
        self.root = os.path.realpath(root)
        self.project = os.path.join(self.root, "project")
        self.home = os.path.join(self.root, "home")
        self.bin = os.path.join(self.root, "bin")
        self.logdir = os.path.join(self.root, "log")
        self.log = os.path.join(self.logdir, "run")
        self.tmp = os.path.join(self.root, "tmp")
        for d in (self.project, self.home, self.bin, self.logdir, self.tmp):
            os.makedirs(d, exist_ok=True)
        fake = os.path.join(self.bin, "._fake")
        with open(fake, "w", encoding="utf-8") as f:
            f.write(FAKE)
        os.chmod(fake, 0o755)
        for name in sorted(names):
            p = os.path.join(self.bin, name)
            if not os.path.lexists(p):
                os.symlink("._fake", p)
        for rel, text in (files or {}).items():
            p = os.path.join(self.root, rel)
            os.makedirs(os.path.dirname(p), exist_ok=True)
            with open(p, "w", encoding="utf-8") as f:
                f.write(text.replace("{W}", self.root))
        self.baseline = self._snapshot()

    def _snapshot(self):
        seen = set()
        for base in (self.project, self.home):
            for d, dirs, fnames in os.walk(base):
                for x in dirs + fnames:
                    seen.add(os.path.join(d, x))
        return seen

    def reset(self):
        """前の行が作ったファイルを消す (行ごとの結果を、走らせた順に依らなくする)。"""
        for p in sorted(self._snapshot() - self.baseline, reverse=True):
            try:
                if os.path.isdir(p) and not os.path.islink(p):
                    shutil.rmtree(p, ignore_errors=True)
                else:
                    os.unlink(p)
            except OSError:
                pass
        for x in os.listdir(self.logdir):
            try:
                os.unlink(os.path.join(self.logdir, x))
            except OSError:
                pass

    def short(self, s):
        return ZSH_TMP_RE.sub(r"\1*", s.replace(self.root, "<W>"))


def _parse_log(text):
    name, pwd, args_s, env_s = text.split(FS, 3)
    args = args_s.split(RS)[:-1]
    env = {}
    for item in env_s.split("\0"):
        k, eq, v = item.partition("=")
        if eq:
            env[k] = v
    return name, pwd, args, env


def run_shell(world, shell, cmd, env):
    """1 つのシェルで 1 行を走らせる。{"runs": [[name, argv, cwd, env の差], ...], "rc", "syn", "err"} か "timeout"。"""
    world.reset()
    r, w = os.pipe()
    keep = fcntl.fcntl(w, fcntl.F_DUPFD, KEEP_FD)
    os.close(w)
    try:
        proc = subprocess.Popen(SHELLS[shell] + [cmd], cwd=world.project, env=env, stdin=subprocess.DEVNULL,
                                stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, pass_fds=(keep,),
                                start_new_session=True)
    finally:
        os.close(keep)
    deadline = time.monotonic() + TIMEOUT
    timed_out = False
    try:
        _, err = proc.communicate(timeout=TIMEOUT)
    except subprocess.TimeoutExpired:
        timed_out = True
        err = b""
    # 背景に残った起動が書き終わるまで待つ (pipe の書き込み側を持つプロセスが居なくなると EOF になる)
    while not timed_out:
        left = deadline - time.monotonic()
        if left <= 0:
            timed_out = True
            break
        ready, _, _ = select.select([r], [], [], left)
        if ready and not os.read(r, 4096):
            break
    os.close(r)
    if timed_out:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except OSError:
            pass
        proc.wait()
        return "timeout"
    runs = []
    for x in os.listdir(world.logdir):
        with open(os.path.join(world.logdir, x), encoding="utf-8", errors="surrogateescape", newline="") as lf:
            text = lf.read()
        if text.count(FS) < 3:
            continue
        name, pwd, args, cenv = _parse_log(text)
        delta = {}
        mine = machine_values()
        for k in sorted(set(cenv) | set(env)):
            if k in NOISE_ENV:
                continue
            if cenv.get(k) != env.get(k):
                if k in cenv and cenv[k] == mine.get(k):
                    delta[k] = MACHINE_ENV[k]
                else:
                    delta[k] = world.short(cenv[k]) if k in cenv else None
        runs.append([name, [world.short(a) for a in args], world.short(pwd), delta])
    runs.sort(key=lambda x: json.dumps(x, ensure_ascii=True, sort_keys=True))
    text = err.decode("utf-8", errors="replace")
    return {"runs": runs, "rc": proc.returncode, "syn": bool(SYNTAX_RE.search(text)), "err": bool(text.strip()),
            "_err": text}


def run_row(world, row):
    """1 行を両方のシェルで走らせる。{"bash": ..., "zsh": ...} か {"refuse": 理由}。"""
    cmd = row["cmd"].replace("{W}", world.root)
    why = refuse(cmd, world.root)
    if why:
        return {"refuse": why}
    env = {"PATH": world.bin, "HOME": world.home, LOG_VAR: world.log,
           "TMPPREFIX": os.path.join(world.tmp, "zsh"), "TMPDIR": world.tmp}
    for key in ("launch", "shellvars"):
        env.update({k: v.replace("{W}", world.root) for k, v in (row.get(key) or {}).items()})
    return {name: run_shell(world, name, cmd, env) for name in SHELLS}


def _strip(rec):
    return {k: ({kk: vv for kk, vv in v.items() if kk != "_err"} if isinstance(v, dict) else v)
            for k, v in rec.items()}


def record(rows, files, workers=8):
    """rows を走らせ、{id: {"bash": ..., "zsh": ...}} を返す。"""
    names = vocabulary([r["cmd"] for r in rows] + [v for r in rows for v in (r.get("shellvars") or {}).values()])
    out = {}
    with tempfile.TemporaryDirectory(prefix="shellread-oracle-") as tmp:
        chunks = [rows[i::workers] for i in range(workers)]

        def work(i):
            world = World(os.path.join(tmp, f"w{i}"), names, files)
            return [(r["id"], _strip(run_row(world, r))) for r in chunks[i]]

        with ThreadPoolExecutor(workers) as ex:
            for part in ex.map(work, range(workers)):
                out.update(part)
    return out


def main(argv):
    if len(argv) == 2 and argv[0] == "probe":
        row = {"id": "probe", "cmd": argv[1]}
        with tempfile.TemporaryDirectory(prefix="shellread-oracle-") as tmp:
            world = World(tmp, vocabulary([argv[1]]), {"project/f": "x\n"})
            res = run_row(world, row)
        for shell, r in res.items():
            if not isinstance(r, dict):
                print(f"{shell}: {r}")
                continue
            print(f"{shell}: rc={r['rc']} syn={r['syn']} {r['_err'].strip()[:200]!r}")
            for name, args, cwd, delta in r["runs"]:
                print(f"    {name} {args} cwd={cwd} env={delta}")
        return 0
    if len(argv) == 2 and argv[0] == "record":
        if not shells_ready():
            print("bash 3.2 と zsh が要る", file=sys.stderr)
            return 2
        if os.geteuid() == 0:
            # uid 0 とログイン名 root は、コーパスのコマンドが入れる値 (`export USERNAME=root`・`UID=0`) と
            # 区別できず、記録が走らせた機械で変わる
            print("root では記録を作らない (機械の値とコマンドが入れた値を区別できない)", file=sys.stderr)
            return 2
        sys.path.insert(0, HERE)
        import corpus  # noqa: E402
        import records  # noqa: E402
        rows = corpus.rows()
        t0 = time.monotonic()
        res = record(rows, corpus.world_files())
        records.write(argv[1], rows, res, shell_versions())
        print(f"{len(rows)} 行 / {time.monotonic() - t0:.0f} 秒 → {argv[1]}")
        return 0
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
