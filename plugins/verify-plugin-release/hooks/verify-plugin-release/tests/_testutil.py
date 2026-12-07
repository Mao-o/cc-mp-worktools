"""テスト共通: plugin の hook ディレクトリを sys.path に通し、使い捨て git repo を作る。"""
from __future__ import annotations

import atexit
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from collections.abc import Iterable, Mapping
from pathlib import Path
from unittest import mock

_PKG_DIR = Path(__file__).resolve().parent.parent
if str(_PKG_DIR) not in sys.path:
    sys.path.insert(0, str(_PKG_DIR))

# テストの repo で git に自動 gc / maintenance を起こさせない設定 (key, value)。
#
# `git commit` / `fetch` は終わりに `git maintenance run --auto --detach` を起動する。git 2.55 は
# auto maintenance の既定戦略が geometric で、`.git/objects/17` に loose object が 2 件以上あると
# (loose object 数の見積もり = `objects/17` の件数 × 256 が、しきい値 100 を 256 単位に切り上げた
# 256 を超えると) 小さな repo でも repack が走る。しかも `--detach` は repack の自動条件を判定する前に
# 背景へ切り離すので、commit は待たずに戻る。その repack が `.git/objects/pack` に書いている間に
# `TemporaryDirectory.cleanup()` が走ると、tearDown が `Directory not empty` で落ちる (CI の flaky。
# object の hash 次第なので偶発的)。git 2.50 は gc 戦略でしきい値 (約 6700 個) が高く、同じ条件でも
# 起きないので、gc 戦略が既定の版 (2.50 など) で流すだけでは気付けない。起動そのものは版によらず
# 起きる: 設定で止めない限り、commit のたびに `git maintenance run --auto` が子として起動する。
#
#   maintenance.auto=false: そもそも自動 maintenance を起動しない
#   gc.auto=0: 起動された maintenance の gc を走らせない (git 2.50 では、これだけでは起動は止まらない)
#   maintenance.autoDetach=false / gc.autoDetach=false: 何かが走っても背景へ切り離さない
#     (commit が戻る前に終わる)
#
# env で渡す (`GIT_CONFIG_COUNT`。git 2.31 以上) のは、テストが起動する git と、ゲート (製品コード)
# が起動する git に一括で効かせるため。ただし `git push` の受け側 (`receive-pack`) には届かない:
# ローカルの path へ送るとき git は repo 用の env (`GIT_CONFIG_COUNT` など) を外して起動する。
# 外されない `GIT_CONFIG_GLOBAL` が指す fixture (`hermetic.gitconfig`) にも同じ設定を置き、
# そちらで止める (`HERMETIC_GIT_ENV`)。
NO_BACKGROUND_GIT_SETTINGS = (
    ("maintenance.auto", "false"),
    ("maintenance.autoDetach", "false"),
    ("gc.auto", "0"),
    ("gc.autoDetach", "false"),
)


# 読み取りの期限 (reading.READ_SECONDS) のあとに、子の起動・kill と揺れで足してよい秒数。子で読む形 (CHILD_FROM 以上・上限以下で
# gh と pr を含む) の最悪の実時間の上限は、形ごとに秒数を決めず `READ_SECONDS + ENDS_AFTER_DEADLINE` に揃える (期限があれば遅い形は
# 止まるだけ)。同じプロセスで読む形 (上限を超えるもの・CHILD_FROM 未満) には期限が効かないので、この秒数を使わない
ENDS_AFTER_DEADLINE = 5

# 時間を測るテスト (入力を大きくして線形か・制限時間内に終わるかを確かめるもの) は、1 件で数秒の CPU を使うので、
# 環境変数 RUN_TIMING_TESTS=1 のときだけ走らせる (全体検査と CI は立てる)
timing_test = unittest.skipUnless(os.environ.get("RUN_TIMING_TESTS") == "1", "時間を測るテスト (RUN_TIMING_TESTS=1 で走る)")


# 別プロセスで走らせる時間の測定。hook が時間切れになるとコマンドは素通しになるので、固まっても suite を止めない
_SCALING_SCRIPT = """\
import json, sys, time
import command
command._READ_LIMIT = 10 ** 9  # 大きさの上限の手前の読みを測る (上限を超えると読まずに終わる)
{setup}
cases, sizes, rounds = json.load(sys.stdin)
best = {{}}
for name, (head, unit, tail) in cases.items():
    texts = [head + unit * k + tail for k in sizes]
    times = [float("inf")] * len(texts)
    for _ in range(rounds):
        for i, s in enumerate(texts):
            t = time.perf_counter()
            {call}
            times[i] = min(times[i], time.perf_counter() - t)
    best[name] = times
print(json.dumps(best))
"""
# 4 倍の入力で、線形なら約 4 倍、2 乗なら約 16 倍。形ごとに見る (まとめて測ると、重い形に軽い形の 2 乗が隠れる)
_LINEAR_RATIO_LIMIT = 8.0
# 大きい入力が伸びないのは線形の確認になっていない (早期終了で読んでいない、前半で止まる入力を測っている)
_LINEAR_RATIO_FLOOR = 1.5
# 機械の速さに依らない、固まっていないことの確認。Windows の runner は手元の 4 倍ほど遅い
_LINEAR_LARGE_LIMIT = 10.0


def _measure_scaling(test, setup, call, cases, sizes, rounds=3) -> dict[str, list[float]]:
    script = _SCALING_SCRIPT.format(setup=setup, call=call)
    try:
        r = subprocess.run(
            [sys.executable, "-c", script], cwd=_PKG_DIR, input=json.dumps([cases, sizes, rounds]),
            capture_output=True, text=True, timeout=120,
        )
    except subprocess.TimeoutExpired:
        test.fail(f"120 秒を超えた: {sorted(cases)}")
    test.assertEqual(r.returncode, 0, r.stderr)
    return json.loads(r.stdout)


def assert_linear(test, setup: str, call: str, cases: Mapping[str, tuple[str, str, str]], sizes=(2000, 8000)) -> None:
    """(head, unit, tail) の unit の繰り返しで `call` (文字列 s を読む文) の時間が線形に伸びることを確かめる。

    小さい入力が数 ms だと比がタイマーの揺れに負けるので、入力を大きくし、大小を交互に測った最小値で比べる。
    揺れは時間を増やす側にしか働かないので、比が範囲の外の形だけ測り直して最小値を取る (2 乗の形は何度測っても上限を
    超え、読まずに終わる形は何度測っても下限を割る)。
    """
    best = _measure_scaling(test, setup, call, dict(cases), list(sizes))
    outside = {
        k: cases[k] for k, (small, large) in best.items()
        if not _LINEAR_RATIO_FLOOR < large / small < _LINEAR_RATIO_LIMIT
    }
    if outside:
        for name, times in _measure_scaling(test, setup, call, outside, list(sizes), rounds=5).items():
            best[name] = [min(a, b) for a, b in zip(best[name], times)]
    for name, (small, large) in best.items():
        with test.subTest(name=name):
            test.assertLess(large, _LINEAR_LARGE_LIMIT, (small, large))
            test.assertLess(large / small, _LINEAR_RATIO_LIMIT, (small, large))
            test.assertGreater(large / small, _LINEAR_RATIO_FLOOR, (small, large))


def git_config_env(settings: tuple[tuple[str, str], ...]) -> dict[str, str]:
    """`(key, value)` の並びを `GIT_CONFIG_COUNT` / `GIT_CONFIG_KEY_n` / `GIT_CONFIG_VALUE_n` にする。

    件数は並びから数える。手で書くと、項目を足し引きしたときに COUNT がずれる: 多ければ git が
    全コマンドで `missing config key` と言って落ち、少なければ末尾の設定が黙って無視される。
    """
    env = {"GIT_CONFIG_COUNT": str(len(settings))}
    for i, (key, value) in enumerate(settings):
        env[f"GIT_CONFIG_KEY_{i}"] = key
        env[f"GIT_CONFIG_VALUE_{i}"] = value
    return env


# 開発者の ~/.gitconfig でテストが揺れないよう、git にグローバル/システム設定を読ませない
# (例: diff.renames=false だとゲートが読む `diff --name-only` の一覧が、status.showUntrackedFiles=no
# だと `status --porcelain` の未追跡が変わる。ゲートはこの出力で判定する)。global の代わりに読ませる
# のは tests 配下の fixture で、自動 maintenance を止める設定 (`NO_BACKGROUND_GIT_SETTINGS` と
# `receive.autogc`) だけを持つ。
#
# 既定の除外ファイル (`$XDG_CONFIG_HOME/git/ignore`、未設定なら `~/.config/git/ignore`) は
# `GIT_CONFIG_GLOBAL` では外れない (実測)。ゲートは `status --porcelain` (未追跡を含む) を読み、テストの
# commit は `git add -A` なので、開発者の除外ファイルに効く pattern があるとテストの前提が変わる。
# 外さないと (実測): `.claude/` があると設定 file (`.claude/verify-plugin-release.json`) が commit されず、
# commit するテストが `git commit` の失敗 (`CalledProcessError`) で落ちる。`*.py` があると、未追跡の
# `.py` が status に出ず (`KeyError`)、commit にも入らない。そこで `XDG_CONFIG_HOME` を空の dir に向ける
# (`EMPTY_XDG_CONFIG_HOME`)。空でない `XDG_CONFIG_HOME` があれば、git は `~/.config` には戻らない (実測)。
#
# 止める経路は 2 本あり、どちらも外さない:
#   - env の `GIT_CONFIG_COUNT`: repo 自身の config より優先される。ただし `receive-pack` には届かない
#   - global の fixture: `receive-pack` にも届く。ただし repo 自身の config には負ける
# fixture はテストから `git config --global` で書かないこと (tracked の file が書き換わる)。
HERMETIC_GIT_CONFIG = str(Path(__file__).resolve().parent / "hermetic.gitconfig")
EMPTY_XDG_CONFIG_HOME = tempfile.mkdtemp(prefix="vpr-xdg-")
atexit.register(shutil.rmtree, EMPTY_XDG_CONFIG_HOME, ignore_errors=True)
HERMETIC_GIT_ENV = {
    "GIT_CONFIG_GLOBAL": HERMETIC_GIT_CONFIG,
    "GIT_CONFIG_NOSYSTEM": "1",
    "XDG_CONFIG_HOME": EMPTY_XDG_CONFIG_HOME,
    **git_config_env(NO_BACKGROUND_GIT_SETTINGS),
}

# 外側の env にあると、テストの git が別の repo や別の config、別の template を見てしまう変数。git の hook や
# `git -c` の配下から suite を流すと入る。外さないと、repo を作る helper の `init` / `config` / `commit` が外側の
# repo に書き込む (`GIT_DIR` など)。`GIT_CONFIG_PARAMETERS` は `GIT_CONFIG_COUNT` に勝ち、旧来の
# `GIT_CONFIG` があると `git config` の読み書き先がその file になる。`GIT_TEMPLATE_DIR` は helper の `git init`
# が写す template を差し替える: template の `hooks/pre-commit` が helper の commit で走り、`info/exclude` が
# 除外する file は commit から外れる (いずれも実測)。外せば `git init` は既定の template を使う (global の
# `init.templateDir` は、`GIT_CONFIG_GLOBAL` が指す fixture に無い)。
# `hermetic_env()` と `HermeticGitTestCase` が外す。
OUTER_GIT_LEAK_ENV = (
    "GIT_DIR",
    "GIT_WORK_TREE",
    "GIT_INDEX_FILE",
    "GIT_COMMON_DIR",
    "GIT_OBJECT_DIRECTORY",
    "GIT_ALTERNATE_OBJECT_DIRECTORIES",
    "GIT_NAMESPACE",
    "GIT_CONFIG",
    "GIT_CONFIG_PARAMETERS",
    "GIT_TEMPLATE_DIR",
)


def hermetic_env(base: Mapping[str, str] | None = None) -> dict[str, str]:
    """git を起動するときの env。

    `base` (既定は `os.environ`) から `OUTER_GIT_LEAK_ENV` を外し、`HERMETIC_GIT_ENV` を足す。
    `HERMETIC_GIT_ENV` を後から足すので、外側の env に同じ名前の変数があっても定数が勝つ。
    """
    env = {k: v for k, v in (os.environ if base is None else base).items() if k not in OUTER_GIT_LEAK_ENV}
    env.update(HERMETIC_GIT_ENV)
    return env


class HermeticGitTestCase(unittest.TestCase):
    """ゲート (製品コード) を in-process で動かすテストの基底クラス。

    `runner.run` は env を渡さず `os.environ` を継ぐので、ゲートが起動する git に設定を届けるには
    テスト側で `os.environ` に張る。`HERMETIC_GIT_ENV` を当て、外側の repo / config / template を指す変数
    (`OUTER_GIT_LEAK_ENV`) を外す (`mock.patch.dict` の中なので、テストが終われば元に戻る)。
    repo を作る `sh` / `init_bare_origin` は自分で env を足すので、この基底クラスに依存しない
    (patch していないクラスが repo を作っても止まる)。ゲートを subprocess で起動する側は、
    `launch_hook` が起動のたびに env を組む。
    """

    def setUp(self) -> None:
        super().setUp()
        patcher = mock.patch.dict(os.environ, HERMETIC_GIT_ENV)
        patcher.start()
        self.addCleanup(patcher.stop)
        for name in OUTER_GIT_LEAK_ENV:
            os.environ.pop(name, None)


def sh(cwd: Path, *args: str) -> str:
    # `hermetic_env()` は毎回足す。テストクラス側の env patch に頼ると、patch していない
    # クラスが repo を作った時点で自動 maintenance が復活する (patch 済みなら同じ値の上書き)。
    r = subprocess.run(
        ["git", *args], cwd=str(cwd), env=hermetic_env(), capture_output=True, text=True, encoding="utf-8", check=True
    )
    return r.stdout


# hook (subprocess でも in-process でも) に持ち込まない外側の env。mode の指定、gh の宛先の指定 (GH_HOST / GH_REPO)、
# cd の探索先 (CDPATH)。subprocess の `hook_process_env` と in-process の `RoutingTest` の両方がこの定数から外す
# (別々に書くと、片方にだけ足して食い違う: 外側に GH_REPO があると subprocess の E2E だけが偽の赤になった)
HOOK_ENV_DROP = ("VERIFY_PLUGIN_RELEASE_MODE", "GH_HOST", "GH_REPO", "CDPATH")
_HOOK_DROP = HOOK_ENV_DROP


def path_without_claude(path: str | None = None) -> str:
    """`path` (既定は環境の PATH) から claude のあるディレクトリを外した PATH。git も同じ場所にあれば残す。

    CI には claude が無く、ゲートは `claude plugin validate` を SKIP する。手元で実物が見つかると、ゲートのたびに
    validate を起動し (1 回約 0.3 秒)、結果も CLI の版に左右される。テストが起動するゲートの PATH はこれにして、
    手元でも CI と同じ経路を通す。
    """
    dirs = (os.environ.get("PATH", "") if path is None else path).split(os.pathsep)
    return os.pathsep.join(d for d in dirs if not shutil.which("claude", path=d) or shutil.which("git", path=d))


def hook_process_env(drop: Iterable[str] = _HOOK_DROP, extra: Mapping[str, str] | None = None) -> dict[str, str]:
    """hook を subprocess で起動するときの env。ゲートが起動する git はこれを継ぐ (`runner.run` は env を渡さない)。

    `os.environ` から `drop` を外し、`hermetic_env` を通し、PATH から claude を外してから、最後に `extra` を足す。
    """
    dropped = set(drop)
    env = hermetic_env({k: v for k, v in os.environ.items() if k not in dropped})
    env["PATH"] = path_without_claude(env.get("PATH", ""))
    env.update(extra or {})
    return env


def launch_hook(
    args: Iterable[str] = (),
    *,
    input: str | bytes | None = None,
    text: bool = True,
    drop: Iterable[str] = _HOOK_DROP,
    env_extra: Mapping[str, str] | None = None,
    python_flags: Iterable[str] = (),
) -> subprocess.CompletedProcess:
    """hook (`__main__.py`) を subprocess で起動する。テストが hook を起動する経路はここだけにする。

    env を組む `hook_process_env` をここに閉じておくと、起動のたびに env を足し忘れる箇所が生まれない。
    """
    kwargs: dict[str, object] = {"capture_output": True, "env": hook_process_env(drop, env_extra), "timeout": 120}
    if text:
        kwargs.update(text=True, encoding="utf-8")
    return subprocess.run([sys.executable, *python_flags, str(_PKG_DIR), *args], input=input, **kwargs)


def run_hook(
    payload: dict | str,
    env_extra: Mapping[str, str] | None = None,
    *,
    python_flags: Iterable[str] = (),
    drop: Iterable[str] = _HOOK_DROP,
) -> dict | None:
    """PreToolUse の入力 (dict か、そのままの文字列) を hook に渡し、出力の JSON を返す (出力なしは None)。"""
    data = payload if isinstance(payload, str) else json.dumps(payload)
    r = launch_hook(input=data, env_extra=env_extra, python_flags=python_flags, drop=drop)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout) if r.stdout.strip() else None


def write(root: Path, rel: str, content: str) -> None:
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "w", encoding="utf-8", newline="\n") as f:
        f.write(content)


def write_json(root: Path, rel: str, data: object) -> None:
    write(root, rel, json.dumps(data, indent=2) + "\n")


def commit_all(root: Path, msg: str) -> None:
    sh(root, "add", "-A")
    sh(root, "commit", "-q", "-m", msg)


PASSING_TEST = "import unittest\n\nclass T(unittest.TestCase):\n    def test_ok(self):\n        self.assertTrue(True)\n"
FAILING_TEST = "import unittest\n\nclass T(unittest.TestCase):\n    def test_ng(self):\n        self.fail('boom')\n"


def add_plugin(root: Path, name: str, version: str | None = "0.1.0", tests: str | None = PASSING_TEST) -> None:
    manifest: dict[str, object] = {"name": name, "description": f"{name} plugin"}
    if version is not None:
        manifest["version"] = version
    write_json(root, f"plugins/{name}/.claude-plugin/plugin.json", manifest)
    write(root, f"plugins/{name}/CHANGELOG.md", "# Changelog\n")
    write(root, f"plugins/{name}/hooks/{name}/__main__.py", "print('hi')\n")
    if tests is not None:
        write(root, f"plugins/{name}/hooks/{name}/tests/__init__.py", "")
        write(root, f"plugins/{name}/hooks/{name}/tests/test_x.py", tests)


_TEMPLATES: dict[tuple[str, ...], Path] = {}


def make_marketplace(root: Path, plugins: list[str]) -> Path:
    """main に 1 commit ある marketplace repo を作る。

    git の初期化と初回 commit (subprocess 7 回、約 0.12 秒) はどのテストでも同じなので、plugin の組ごとに
    1 度だけ `build_marketplace` で作り、以降はディレクトリごとコピーする (約 0.01 秒)。helper が起動する
    git を見る床 (`test_hermetic_env.py`) はコピーでは何も起動されないので、`build_marketplace` を直接呼ぶ。
    """
    key = tuple(plugins)
    if key not in _TEMPLATES:
        base = Path(tempfile.mkdtemp(prefix="vpr-tpl-"))
        atexit.register(shutil.rmtree, base, ignore_errors=True)
        _TEMPLATES[key] = build_marketplace(base / "repo", plugins)
    shutil.copytree(_TEMPLATES[key], root, dirs_exist_ok=True)
    return root


def build_marketplace(root: Path, plugins: list[str]) -> Path:
    """`make_marketplace` の template を作る。毎回 git で作り直す (コピーしない)。"""
    root.mkdir(parents=True, exist_ok=True)
    sh(root, "init", "-q", "-b", "main")
    sh(root, "config", "user.name", "Test")
    sh(root, "config", "user.email", "test@example.com")
    sh(root, "config", "commit.gpgsign", "false")
    sh(root, "config", "core.autocrlf", "false")
    write_json(
        root,
        ".claude-plugin/marketplace.json",
        {
            "name": "demo-market",
            "owner": {"name": "Demo"},
            "metadata": {"description": "demo"},
            "plugins": [{"name": p, "source": f"./plugins/{p}"} for p in plugins],
        },
    )
    for p in plugins:
        add_plugin(root, p)
    commit_all(root, "init")
    return root


def init_bare_origin(parent: Path, name: str = "origin.git") -> Path:
    """push 先の bare repo を作り、そのパス (`parent/name`) を返す。

    `git push` がローカルの path へ送るとき、受け側の `receive-pack` は `GIT_CONFIG_COUNT` など
    repo 用の env を外されて起動する (git が意図的にそうする)。受け取った後に走る自動 maintenance
    (`receive.autogc`) は、外されない `GIT_CONFIG_GLOBAL` の fixture が止めるので、`git init --bare`
    を直接呼んだ bare repo でも止まる。ここでは同じ設定を repo 自身の config にも書く (二重の備え):
    global の指定が外れても、この helper で作った bare repo は止まる。
    """
    sh(parent, "init", "--bare", "-q", name)
    path = parent / name
    for key, value in (*NO_BACKGROUND_GIT_SETTINGS, ("receive.autogc", "false")):
        sh(path, "config", key, value)
    return path


def bump(root: Path, name: str, version: str) -> None:
    rel = f"plugins/{name}/.claude-plugin/plugin.json"
    data = json.loads((root / rel).read_text(encoding="utf-8"))
    data["version"] = version
    write_json(root, rel, data)
