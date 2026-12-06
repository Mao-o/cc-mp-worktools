#!/usr/bin/env python3
"""自律開発ループ (.claude/loop.md) の状態記録・計測・CI・統合を担う CLI。

雛形: 並列レーン型ループ (branch CI → main push の経路) の制御スクリプト。<repo>/.claude/loop/tools/ に置いて使う。
プロジェクトごとに書き換えるのは次のもの:
  - WORKFLOW          : branch で手動起動する CI の workflow ファイル名 (workflow_dispatch 必須)
  - BRANCH_PREFIX     : ループが所有して push する branch の接頭辞
  - EXPECTED_GH_LOGIN : gh の active account の期待値 (None なら origin の owner。org の repo では明示)
  - _lane_checks()    : main が前進していたときに merge 結果へ回すレーン範囲の検査
  - GUARDED           : 改変を監視する brief のファイル名
  - cmd_integrate()   : scope の置き場 (plugins/<scope>/) と統合先の branch 名 (main)。cmd_cleanup も main を見る
  - cmd_ci_wait()     : 失敗に数えない job 名 (validate-latest-canary で始まるもの)。自分の CI の job 名に合わせる
  - loop.md の節番号  : _check_gh_account のエラー文 (§5 の exit 7) と docs guard のコメント (§1)
  - 排他              : integrate は merge.lock に flock (fcntl) を取る。ロックは OS が持ち、process が
                        終われば (kill を含む) 外れるので、残ったロックの取り直しは無い。ファイルの中身は
                        読まない。fcntl の無い環境 (Windows) では integrate は動かない。1 台・1 つの checkout の
                        前提 (ロックはこの loopctl.py を置いた checkout の merge.lock なので、別の clone から回す
                        brain どうしは排他されない。ネットワーク FS 上の repo・複数の機械・複数の clone で回すなら、
                        共有できるロックに差し替える)
  - 期限              : GIT_TIMEOUT / CHECK_TIMEOUT。ロックを持ったまま流す git と検査が終わらないと以後の integrate が
                        BUSY を返し続けるので、期限で止めて失敗で終える。検査の期限は自分の suite の最長に合わせる
統合経路を「PR + bot」や「直接 push」にするなら ci-start / ci-wait / integrate を差し替える。

brain (main セッション) だけが使う。サブエージェントには使わせない。

    event LANE TYPE [k=v ...]   レーンの状態遷移を events.jsonl に追記する
    status                      終端していないレーンの一覧
    report [--last N]           工程別の所要時間・手戻り・品質の集計 (retro 用)
    ci-start LANE WT BRANCH     WT の HEAD を origin/BRANCH に push し CI を起動する
    ci-wait LANE RUN            CI の完了を待ち ci_pass / ci_fail を記録する (background で回す)
    integrate LANE SHA BRANCH --scope S --msg-file F [--dry-run]
                                CI green の SHA を origin/main に merge して push する
    cleanup WT [--force]        merge 済みレーンの worktree と local branch を消す (event の wt= で記録したレーンだけ)
    docs-snapshot / docs-check  loop.md と .claude/loop/ の改変検出 (subagent は提案のみ)

events.jsonl は append-only。1 行 = {"ts", "lane", "type", "data"}。
状態はこのファイルと git / tracker から毎 tick 再構成する (セッション記憶に依存しない)。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import statistics
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

try:
    import fcntl
except ImportError:  # Windows には無い。integrate だけが使うので、他のサブコマンドは動かす
    fcntl = None

TOOLS = Path(__file__).resolve().parent
LOOP_DIR = TOOLS.parent
REPO = LOOP_DIR.parent.parent
EVENTS = LOOP_DIR / "events.jsonl"
DOCS_HASH = LOOP_DIR / ".docs.sha256.json"
TMP = LOOP_DIR / "tmp"
LOCK = LOOP_DIR / "merge.lock"
WORKFLOW = "validate.yml"
BRANCH_PREFIX = "loop/"
# gh の active account の期待値。None なら origin の owner を使う (org の repo では明示する)
EXPECTED_GH_LOGIN: str | None = None
# 外部コマンドの期限 (秒)。integrate は merge.lock を持ったまま git と検査を流すので、どれかが終わらないと
# 以後の integrate が BUSY を返し続ける。期限を過ぎたら止めて失敗で終え (ロックは finally で外れる)、次の tick で再試行できるようにする。
#   GIT_TIMEOUT   : git 1 回あたり (fetch / push / worktree / merge)。通信と checkout が主で、数分あれば足りる
#   CHECK_TIMEOUT : _lane_checks の unittest と検査 script の 1 本あたり。suite の最長に余裕を足した値にする
TIMEOUT_RC = 124
GIT_TIMEOUT = 300
CHECK_TIMEOUT = 1800
# lane 名は tmp の下のディレクトリ名に使う。/ や .. を通すと tmp の外を指せるので、形を限る
LANE_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")

TYPES = {
    "dispatched", "l1_done", "gate_pass", "gate_fail",
    "review_dispatched", "review_done", "fix_dispatched", "fix_done",
    "ci_started", "ci_pass", "ci_fail",
    "merged", "aborted", "escalated",
    "escape", "retro", "audit", "note",
}
TERMINAL = {"merged", "aborted", "escalated"}
# 状態 (直前のイベント) → 次のイベントまでの区間に付ける工程名
STAGE = {
    "dispatched": "L1 実装",
    "l1_done": "待ち→gate",
    "gate_fail": "待ち→fix",
    "gate_pass": "待ち→review",
    "review_dispatched": "review",
    "review_done": "待ち→次工程",
    "fix_dispatched": "fix",
    "fix_done": "待ち→gate",
    "ci_started": "CI",
    "ci_fail": "待ち→fix",
    "ci_pass": "統合",
}
# escape は「merge 済みレーンの欠陥が後で見つかった」記録で、レーンの状態遷移ではない
# (lane 欄に原因レーンを書く)。状態遷移に混ぜると merge 済みレーンが非終端に戻って見える
LANE_EVENTS = TYPES - {"retro", "audit", "note", "escape"}


# ---------------------------------------------------------------- 共通

def now() -> datetime:
    return datetime.now(timezone.utc)


def iso(dt: datetime) -> str:
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_ts(s: str) -> datetime:
    return datetime.strptime(s, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)


def die(msg: str, code: int = 2) -> None:
    print(f"ERROR: {msg}", file=sys.stderr)
    sys.exit(code)


def _kill_tree(proc: subprocess.Popen[str]) -> None:
    """子とその子孫を止める。sh() は子を新しい process group に入れているので、group ごと送る
    (子だけを kill すると、孫が pipe を持ったまま残り、読み取りが終わらない)。"""
    try:
        if hasattr(os, "killpg"):
            os.killpg(proc.pid, 9)
        else:
            proc.kill()
    except OSError:
        pass


def sh(args: list[str], cwd: Path | None = None, check: bool = True,
       env: dict[str, str] | None = None, timeout: float | None = None) -> subprocess.CompletedProcess[str]:
    """外部コマンドを流す。timeout (秒) を過ぎたら子の process group を止め、終了コード TIMEOUT_RC で返す
    (check=True なら die)。timeout=None は待ち続ける (ci-wait の `gh run watch` のように、長さが決まらないものだけ)。"""
    proc = subprocess.Popen(args, cwd=str(cwd) if cwd else None, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                            text=True, stdin=subprocess.DEVNULL, start_new_session=True,
                            env={**os.environ, **env} if env else None)
    try:
        out, err = proc.communicate(timeout=timeout)
        p = subprocess.CompletedProcess(args, proc.returncode, out, err)
    except subprocess.TimeoutExpired:
        _kill_tree(proc)
        try:
            out, err = proc.communicate(timeout=10)
        except subprocess.TimeoutExpired:
            out, err = "", ""
        p = subprocess.CompletedProcess(
            args, TIMEOUT_RC, out or "", f"{err or ''}TIMEOUT: {timeout:g} 秒で終わらず止めた: {' '.join(args[:4])} …\n")
    if check and p.returncode != 0:
        die(f"{' '.join(args[:4])} … (exit {p.returncode})\n{p.stdout}{p.stderr}".rstrip(), 2)
    return p


def git(*args: str, cwd: Path = REPO, check: bool = True,
        timeout: float = GIT_TIMEOUT) -> subprocess.CompletedProcess[str]:
    """timeout の既定は GIT_TIMEOUT (秒)。"""
    return sh(["git", "-C", str(cwd), *args], check=check, timeout=timeout)


def load_events() -> list[dict]:
    if not EVENTS.exists():
        return []
    out = []
    for i, line in enumerate(EVENTS.read_text(encoding="utf-8").splitlines(), 1):
        line = line.strip()
        if not line:
            continue
        try:
            ev = json.loads(line)
        except json.JSONDecodeError:
            print(f"WARN: events.jsonl:{i} を読めない (無視)", file=sys.stderr)
            continue
        if (not isinstance(ev, dict) or not {"ts", "lane", "type"} <= ev.keys()
                or not all(isinstance(ev[k], str) for k in ("ts", "lane", "type"))
                or not isinstance(ev.get("data", {}), dict)):
            print(f"WARN: events.jsonl:{i} は ts / lane / type (文字列) と data (object) を持つ行ではない (無視)",
                  file=sys.stderr)
            continue
        try:
            parse_ts(ev["ts"])
        except ValueError:
            print(f"WARN: events.jsonl:{i} の ts が読めない (無視)", file=sys.stderr)
            continue
        out.append(ev)
    return out


def append_event(lane: str, typ: str, data: dict[str, str]) -> dict:
    if typ not in TYPES:
        die(f"未知のイベント種別: {typ} (使えるもの: {', '.join(sorted(TYPES))})")
    ev = {"ts": iso(now()), "lane": lane, "type": typ, "data": data}
    EVENTS.parent.mkdir(parents=True, exist_ok=True)
    with EVENTS.open("a", encoding="utf-8") as f:
        f.write(json.dumps(ev, ensure_ascii=False) + "\n")
    return ev


def by_lane(events: list[dict]) -> dict[str, list[dict]]:
    lanes: dict[str, list[dict]] = {}
    for ev in events:
        if ev.get("type") in LANE_EVENTS:
            lanes.setdefault(ev["lane"], []).append(ev)
    return lanes


def lane_info(evs: list[dict]) -> dict[str, str]:
    """レーンの累積 data (後のイベントが上書き)。"""
    info: dict[str, str] = {}
    for ev in evs:
        info.update({k: str(v) for k, v in ev.get("data", {}).items()})
    return info


# ---------------------------------------------------------------- event / status

def cmd_event(a: argparse.Namespace) -> None:
    if a.type in ("ci_pass", "ci_started"):
        die(f"{a.type} は ci-start / ci-wait だけが書く (integrate はこの記録で CI green を判定する)")
    data = {}
    for kv in a.kv:
        if "=" not in kv:
            die(f"k=v 形式ではない: {kv}")
        k, v = kv.split("=", 1)
        data[k] = v
    ev = append_event(a.lane, a.type, data)
    print(json.dumps(ev, ensure_ascii=False))


def cmd_status(a: argparse.Namespace) -> None:
    lanes = by_lane(load_events())
    t = now()
    rows = []
    for lane, evs in lanes.items():
        last = evs[-1]
        if last["type"] in TERMINAL:
            continue
        info = lane_info(evs)
        age = int((t - parse_ts(last["ts"])).total_seconds() // 60)
        rows.append((lane, info.get("scope", "?"), last["type"], age,
                     info.get("agent", "-"), info.get("wt", "-")))
    if not rows:
        print("稼働中のレーンなし")
        return
    print(f"{'lane':<22} {'scope':<26} {'last':<18} {'min':>4}  agent / wt")
    for lane, scope, typ, age, agent, wt in rows:
        print(f"{lane:<22} {scope:<26} {typ:<18} {age:>4}  {agent} / {wt}")


# ---------------------------------------------------------------- report

def cmd_report(a: argparse.Namespace) -> None:
    events = load_events()
    lanes = by_lane(events)
    done = [(lane, evs) for lane, evs in lanes.items() if evs[-1]["type"] in TERMINAL]
    done.sort(key=lambda x: x[1][-1]["ts"])
    if a.last:
        done = done[-a.last:]
    if not done:
        print("終端したレーンがまだ無い")
        return

    stage_min: dict[str, list[float]] = {}
    totals, outcomes = [], {}
    rework = {"gate_fail": 0, "fix_dispatched": 0, "ci_fail": 0, "review_done": 0}
    p = {"p1": 0, "p2": 0, "p3": 0}
    tickets = 0
    for _, evs in done:
        outcomes[evs[-1]["type"]] = outcomes.get(evs[-1]["type"], 0) + 1
        t0, t1 = parse_ts(evs[0]["ts"]), parse_ts(evs[-1]["ts"])
        totals.append((t1 - t0).total_seconds() / 60)
        for prev, nxt in zip(evs, evs[1:]):
            label = STAGE.get(prev["type"], f"({prev['type']}→)")
            m = (parse_ts(nxt["ts"]) - parse_ts(prev["ts"])).total_seconds() / 60
            stage_min.setdefault(label, []).append(m)
        for ev in evs:
            if ev["type"] in rework:
                rework[ev["type"]] += 1
            if ev["type"] == "review_done":
                for k in p:
                    try:
                        p[k] += int(ev.get("data", {}).get(k, 0))
                    except ValueError:
                        pass
        if evs[-1]["type"] == "merged":
            tk = lane_info(evs).get("tickets", "")
            tickets += len([x for x in tk.split(",") if x])

    window_start = parse_ts(done[0][1][0]["ts"])
    window_end = parse_ts(done[-1][1][-1]["ts"])
    hours = max((window_end - window_start).total_seconds() / 3600, 1e-9)
    merged = outcomes.get("merged", 0)
    n = len(done)
    print(f"対象: 終端レーン {n} 件 ({iso(window_start)} 〜 {iso(window_end)}, {hours:.1f} h)")
    print("結果: " + " / ".join(f"{k} {v}" for k, v in sorted(outcomes.items())))
    print(f"throughput: merge {merged / hours:.2f} lane/h, close {tickets / hours:.2f} ticket/h")
    print(f"レーン所要 (分): 中央値 {statistics.median(totals):.0f} / 最大 {max(totals):.0f}")
    print()
    grand = sum(sum(v) for v in stage_min.values()) or 1e-9
    print(f"{'工程':<14} {'合計分':>7} {'比率':>6} {'中央値':>7} {'回数':>5}")
    for label, mins in sorted(stage_min.items(), key=lambda x: -sum(x[1])):
        print(f"{label:<14} {sum(mins):>7.0f} {sum(mins) / grand:>6.0%} "
              f"{statistics.median(mins):>7.1f} {len(mins):>5}")
    print()
    print(f"手戻り (/レーン): gate FAIL {rework['gate_fail'] / n:.2f} / "
          f"fix {rework['fix_dispatched'] / n:.2f} / CI FAIL {rework['ci_fail'] / n:.2f} / "
          f"review 回数 {rework['review_done'] / n:.2f}")
    print(f"merge 前に捕まえた指摘: P1 {p['p1']} / P2 {p['p2']} / P3 {p['p3']}")
    # escape は窓に関係なく直近 10 merge を見る (品質ガードの判定用)
    merges = [ev for ev in events if ev["type"] == "merged"]
    recent = {ev["lane"] for ev in merges[-10:]}
    esc = [ev for ev in events if ev["type"] == "escape" and ev["lane"] in recent]
    print(f"escape (直近 10 merge 中): {len(esc)} 件" +
          ("  ← 品質ガード発動: 速度の実験は禁止、締める方向のみ" if esc else ""))


# ---------------------------------------------------------------- CI

def _check_gh_account() -> None:
    """この CLI の中の gh / git push は PreToolUse hook (アカウント検証) から見えない。
    hook の代わりに、gh の active account が期待値と一致することをここで確かめる。"""
    want = EXPECTED_GH_LOGIN
    if want is None:
        m = re.search(r"github\.com[:/]([^/]+)/", git("remote", "get-url", "origin").stdout)
        want = m.group(1) if m else None
    if not want:
        return
    p = sh(["gh", "api", "user", "--jq", ".login"], check=False)
    got = p.stdout.strip()
    if p.returncode != 0 or got != want:
        die(f"gh の active account が {got or '取得できない'} で、期待値 {want} と違う "
            f"(loop.md §5 の exit 7 の手順へ)", 7)


def cmd_ci_start(a: argparse.Namespace) -> None:
    wt = Path(a.wt).resolve()
    if not a.branch.startswith(BRANCH_PREFIX):
        die(f"branch 名は {BRANCH_PREFIX} で始めること (ループが所有する branch だけを push する)")
    _check_gh_account()
    if git("status", "--porcelain", cwd=wt).stdout.strip():
        die(f"未 commit の変更がある: {wt}")
    sha = git("rev-parse", "HEAD", cwd=wt).stdout.strip()
    t0 = now()
    git("push", "-q", "origin", f"HEAD:refs/heads/{a.branch}", cwd=wt)
    out = sh(["gh", "workflow", "run", WORKFLOW, "--ref", a.branch], cwd=REPO)
    run_id = ""
    m = re.search(r"/actions/runs/(\d+)", out.stdout + out.stderr)
    if m:
        run_id = m.group(1)
    deadline = time.monotonic() + 90
    while not run_id and time.monotonic() < deadline:
        time.sleep(5)
        lst = sh(["gh", "run", "list", "--workflow", WORKFLOW, "--branch", a.branch,
                  "--event", "workflow_dispatch", "--limit", "5",
                  "--json", "databaseId,createdAt,headSha"], cwd=REPO)
        for r in json.loads(lst.stdout or "[]"):
            if r.get("headSha") == sha and parse_ts(r["createdAt"]) >= t0 - timedelta(seconds=60):
                run_id = str(r["databaseId"])
                break
    if not run_id:
        die("CI run を見つけられない。ci-start をやり直す (ci-wait は ci-start が記録した run だけを受け付ける)")
    append_event(a.lane, "ci_started", {"run": run_id, "sha": sha, "branch": a.branch})
    print(f"run={run_id} sha={sha} branch={a.branch}")
    print(f"次: loopctl.py ci-wait {a.lane} {run_id}  (Bash の run_in_background で)")


def cmd_ci_wait(a: argparse.Namespace) -> None:
    started = {ev.get("data", {}).get("run") for ev in by_lane(load_events()).get(a.lane, [])
               if ev["type"] == "ci_started"}
    if a.run not in started:
        die(f"run {a.run} は lane {a.lane} の ci-start が起動した run ではない。ci-start をやり直す")
    sh(["gh", "run", "watch", a.run, "--interval", "20"], cwd=REPO, check=False)
    v = sh(["gh", "run", "view", a.run, "--json", "conclusion,headSha,jobs"], cwd=REPO)
    info = json.loads(v.stdout)
    concl = info.get("conclusion") or "unknown"
    failed = [j["name"] for j in info.get("jobs", [])
              if j.get("conclusion") not in ("success", "skipped", "neutral")
              and not j["name"].startswith("validate-latest-canary")]
    ok = concl == "success" and not failed
    data = {"run": a.run, "sha": info.get("headSha", ""), "conclusion": concl}
    if failed:
        data["failed_jobs"] = ",".join(failed)
    append_event(a.lane, "ci_pass" if ok else "ci_fail", data)
    print(f"{'PASS' if ok else 'FAIL'} run={a.run} conclusion={concl}"
          + (f" failed={','.join(failed)}" if failed else ""))
    sys.exit(0 if ok else 1)


# ---------------------------------------------------------------- integrate

def _ci_green(lane: str, sha: str) -> bool:
    for ev in reversed(by_lane(load_events()).get(lane, [])):
        if ev["type"] == "ci_pass" and ev.get("data", {}).get("sha") == sha:
            return True
    return False


def _lock_acquire() -> int | None:
    """main を進める権利。merge.lock に排他の flock を待たずに取り、取れたら fd を返す (持っている間は開いたまま)。
    別の process が持っていれば None。

    ロックは開いた fd に付き、process が終われば (kill を含む) OS が外す。ファイルの中身は読まないので、
    空・壊れた中身・別の process に再利用された pid が残っていても判定は変わらない。
    書けないロックファイル (別のユーザーが作った・0444) は読み取りで開く。flock は読み取りの fd でも排他になり、
    解放してもファイルは消さないので、書けないことでエラーにすると、そのファイルが残る間 integrate が止まり続ける。"""
    if fcntl is None:
        die("integrate の排他は fcntl.flock で取る。fcntl の無い環境 (Windows) では integrate は動かない")

    def cannot_open(e: OSError) -> None:
        die(f"ロックファイルを開けない: {LOCK} ({e})。integrate が動いていないことを確かめてから消す")

    try:
        fd = os.open(LOCK, os.O_RDWR | os.O_CREAT, 0o644)
    except PermissionError as e:
        try:
            fd = os.open(LOCK, os.O_RDONLY)
        except OSError:
            cannot_open(e)  # 読み取りでも開けない。ファイルが無いときは、作れなかった理由のほうを出す
    except OSError as e:
        cannot_open(e)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        os.close(fd)
        return None
    except OSError as e:
        os.close(fd)
        die(f"ロックを取れない: {LOCK} ({e})")
    return fd


def _lock_release(fd: int) -> None:
    """fd を閉じると flock が外れる。ファイルは消さない: 消すと、消す前に開いた側と後で作り直した側が
    別のファイルに flock を取り、2 つが同時に持てる。"""
    os.close(fd)


def _lane_checks(work: Path, scope: str) -> tuple[bool, str]:
    """main が進んでいたときだけ、merge 結果に対してレーン範囲の検査を回す。"""
    env = {"PYTHONDONTWRITEBYTECODE": "1"}
    logs = []
    if scope != "root":
        for tdir in sorted((work / "plugins" / scope).rglob("tests")):
            if not tdir.is_dir() or "__pycache__" in tdir.parts:
                continue
            p = sh([sys.executable, "-m", "unittest", "discover", "tests"],
                   cwd=tdir.parent, check=False, env=env, timeout=CHECK_TIMEOUT)
            logs.append(f"[{tdir.parent.relative_to(work)}] exit {p.returncode}\n{p.stderr[-800:]}")
            if p.returncode != 0:
                return False, "\n".join(logs)
    for script in ("check_marketplace_entry_sync.py", "check_codex_manifest_version.py"):
        p = sh([sys.executable, str(work / "scripts" / script)], cwd=work, check=False, env=env,
               timeout=CHECK_TIMEOUT)
        logs.append(f"[{script}] exit {p.returncode}" + (" TIMEOUT (期限内に終わらず止めた)" if p.returncode == TIMEOUT_RC else ""))
        if p.returncode != 0:
            return False, "\n".join(logs) + "\n" + p.stdout[-800:]
    return True, "\n".join(logs)


def cmd_integrate(a: argparse.Namespace) -> None:
    if not LANE_RE.fullmatch(a.lane) or ".." in a.lane:
        die(f"lane 名は英数字と . _ - だけにする (/ と .. は使わない): {a.lane}")
    msg = Path(a.msg_file).resolve()
    if not msg.is_file():
        die(f"merge message ファイルが無い: {msg}")
    if not a.dry_run and not _ci_green(a.lane, a.sha):
        die(f"lane {a.lane} の SHA {a.sha[:10]} に ci_pass が無い。CI green の SHA だけを統合する")
    if not a.branch.startswith(BRANCH_PREFIX):
        die(f"branch 名は {BRANCH_PREFIX} で始めること")
    if a.scope != "root" and (not LANE_RE.fullmatch(a.scope) or ".." in a.scope):
        die(f"scope は plugin 名 (英数字と . _ -) か root にする: {a.scope}")
    if a.scope != "root" and not (REPO / "plugins" / a.scope).is_dir():
        die(f"plugin が無い: plugins/{a.scope}")

    lock_fd: int | None = None
    if not a.dry_run:
        _check_gh_account()
        lock_fd = _lock_acquire()
        if lock_fd is None:
            print(f"BUSY: 別の integrate が実行中 ({LOCK})。次の tick で再試行する", file=sys.stderr)
            sys.exit(6)
    work = TMP / f"int-{a.lane}"
    try:
        for attempt in (1, 2):
            git("fetch", "-q", "origin", "main")
            if work.exists():
                git("worktree", "remove", "--force", str(work), check=False)
                shutil.rmtree(work, ignore_errors=True)
            TMP.mkdir(parents=True, exist_ok=True)
            git("worktree", "add", "-q", "--detach", str(work), "origin/main")
            base = git("rev-parse", "HEAD", cwd=work).stdout.strip()
            mg = git("merge", "--no-ff", "-q", "-F", str(msg), a.sha, cwd=work, check=False)
            if mg.returncode == TIMEOUT_RC:
                git("merge", "--abort", cwd=work, check=False)
                die(f"git merge が期限内に終わらなかった (push しない)\n{mg.stderr}", 2)
            if mg.returncode != 0:
                git("merge", "--abort", cwd=work, check=False)
                print(f"CONFLICT: origin/main ({base[:10]}) と衝突。レーンに main を取り込ませる\n"
                      f"{mg.stdout}{mg.stderr}", file=sys.stderr)
                sys.exit(3)
            advanced = git("merge-base", "--is-ancestor", base, a.sha, cwd=work,
                           check=False).returncode != 0
            if advanced:
                ok, log = _lane_checks(work, a.scope)
                print(log)
                if not ok:
                    print("FAIL: main 取り込み後の検査が落ちた (push しない)", file=sys.stderr)
                    sys.exit(4)
            merge_sha = git("rev-parse", "HEAD", cwd=work).stdout.strip()
            if a.dry_run:
                print(f"DRY-RUN OK: merge={merge_sha} base={base[:10]} main 前進={advanced}")
                return
            push = git("push", "-q", "origin", "HEAD:refs/heads/main", cwd=work, check=False)
            if push.returncode == 0:
                break
            if push.returncode == TIMEOUT_RC:  # 届いたか分からない。再試行せず、次の tick が origin/main から見直す
                print(f"FAIL: main への push が期限内に終わらなかった\n{push.stderr}", file=sys.stderr)
                sys.exit(5)
            if attempt == 2:
                print(f"FAIL: main への push が 2 回拒否された\n{push.stderr}", file=sys.stderr)
                sys.exit(5)
        git("push", "-q", "origin", "--delete", a.branch, check=False)
        append_event(a.lane, "merged", {"merge": merge_sha, "sha": a.sha})
        print(f"MERGED merge={merge_sha} (main を push 済み)")
    finally:
        if work.exists():
            git("worktree", "remove", "--force", str(work), check=False)
        if lock_fd is not None:
            _lock_release(lock_fd)


def cmd_cleanup(a: argparse.Namespace) -> None:
    wt = Path(a.wt).resolve()
    owned = {str(Path(lane_info(evs)["wt"]).resolve()) for evs in by_lane(load_events()).values()
             if lane_info(evs).get("wt")}
    if str(wt) not in owned:
        die(f"events.jsonl にレーンの wt= として記録されていない worktree は消さない: {wt}")
    listing = git("worktree", "list", "--porcelain").stdout
    if f"worktree {wt}\n" not in listing + "\n":
        die(f"worktree として登録されていない: {wt}")
    if wt == REPO:
        die("shared checkout は消さない")
    branch = git("rev-parse", "--abbrev-ref", "HEAD", cwd=wt).stdout.strip()
    head = git("rev-parse", "HEAD", cwd=wt).stdout.strip()
    git("fetch", "-q", "origin", "main")
    merged = git("merge-base", "--is-ancestor", head, "origin/main", check=False).returncode == 0
    dirty = bool(git("status", "--porcelain", cwd=wt).stdout.strip())
    if not a.force and (dirty or not merged):
        die(f"未 merge か未 commit がある (merged={merged} dirty={dirty})。中止レーンなら --force")
    git("worktree", "remove", *(["--force"] if a.force else []), str(wt))
    if branch not in ("HEAD", "main"):
        if merged:
            git("branch", "-D", branch, check=False)
        else:
            print(f"branch {branch} は origin/main に入っていないので残した (不要なら git branch -D {branch})")
    print(f"removed {wt} ({branch})")


# ---------------------------------------------------------------- docs guard
# 対象は「ループの指示とツール」だけ。brain が毎 tick 書く記録 (proposals / revisions /
# audits / events) は対象外 (含めると brain 自身の追記で毎回止まる)。
# 変更を見つけたら差分を出す。不変の節か tools に触れていれば来歴不明として止まり、
# 可変の節だけならユーザーの改訂とみなして記録して続ける (判断は loop.md §1)。

SNAP_DIR = LOOP_DIR / ".snapshot"
GUARDED = ["l1-brief.md", "review-brief.md", "test-audit.md", "retro.md"]


def _doc_files() -> list[Path]:
    files = [REPO / ".claude" / "loop.md", *(LOOP_DIR / n for n in GUARDED),
             *sorted((TOOLS).glob("*.py"))]
    return [f for f in files if f.exists()]


def _hashes() -> dict[str, str]:
    return {str(f.relative_to(REPO)): hashlib.sha256(f.read_bytes()).hexdigest() for f in _doc_files()}


def cmd_docs_snapshot(a: argparse.Namespace) -> None:
    hashes = _hashes()
    shutil.rmtree(SNAP_DIR, ignore_errors=True)
    for rel in hashes:
        dst = SNAP_DIR / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(REPO / rel, dst)
    DOCS_HASH.write_text(json.dumps(hashes, indent=1), encoding="utf-8")
    print(f"snapshot: {len(hashes)} files")


def cmd_docs_check(a: argparse.Namespace) -> None:
    import difflib
    if not DOCS_HASH.exists():
        die("snapshot が無い。docs-snapshot を先に取る")
    old = json.loads(DOCS_HASH.read_text(encoding="utf-8"))
    new = _hashes()
    changed = sorted({k for k in old.keys() | new.keys() if old.get(k) != new.get(k)})
    if not changed:
        print("docs: 変更なし")
        return
    print("brain が記録していない変更: " + ", ".join(changed))
    for rel in changed:
        before = SNAP_DIR / rel
        a_lines = before.read_text(encoding="utf-8").splitlines() if before.exists() else []
        b_lines = (REPO / rel).read_text(encoding="utf-8").splitlines() if (REPO / rel).exists() else []
        diff = list(difflib.unified_diff(a_lines, b_lines, f"snapshot/{rel}", rel, lineterm="", n=1))
        print("\n".join(diff[:80]) + ("\n… (以下略)" if len(diff) > 80 else ""))
    sys.exit(1)


# ---------------------------------------------------------------- main

def main() -> None:
    ap = argparse.ArgumentParser(prog="loopctl.py")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("event")
    s.add_argument("lane")
    s.add_argument("type")
    s.add_argument("kv", nargs="*")
    s.set_defaults(fn=cmd_event)
    sub.add_parser("status").set_defaults(fn=cmd_status)
    s = sub.add_parser("report")
    s.add_argument("--last", type=int, default=0)
    s.set_defaults(fn=cmd_report)
    s = sub.add_parser("ci-start")
    s.add_argument("lane")
    s.add_argument("wt")
    s.add_argument("branch")
    s.set_defaults(fn=cmd_ci_start)
    s = sub.add_parser("ci-wait")
    s.add_argument("lane")
    s.add_argument("run")
    s.set_defaults(fn=cmd_ci_wait)
    s = sub.add_parser("integrate")
    s.add_argument("lane")
    s.add_argument("sha")
    s.add_argument("branch")
    s.add_argument("--scope", required=True, help="plugin 名 または root")
    s.add_argument("--msg-file", required=True)
    s.add_argument("--dry-run", action="store_true")
    s.set_defaults(fn=cmd_integrate)
    s = sub.add_parser("cleanup")
    s.add_argument("wt")
    s.add_argument("--force", action="store_true")
    s.set_defaults(fn=cmd_cleanup)
    sub.add_parser("docs-snapshot").set_defaults(fn=cmd_docs_snapshot)
    sub.add_parser("docs-check").set_defaults(fn=cmd_docs_check)
    a = ap.parse_args()
    # 記録と改変検出は置き場所から repo を決める。写さずに起動すると、別の場所に書き、loop.md を見ない
    if LOOP_DIR.name != "loop" or LOOP_DIR.parent.name != ".claude":
        die(f"<repo>/.claude/loop/tools/ に写してから使う (今の場所: {TOOLS})")
    a.fn(a)


if __name__ == "__main__":
    main()
