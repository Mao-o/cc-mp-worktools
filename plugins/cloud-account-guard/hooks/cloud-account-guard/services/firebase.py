"""Firebase アカウント (プロジェクト) 検証。

accounts.local.json の "firebase" は 2 形式を受け付ける:
- 文字列: `"firebase": "my-project"` — 単一プロジェクト
- オブジェクト: `"firebase": {"default": "proj-dev", "prod": "proj-prod"}`
  alias 名 → project ID のマップ。現在のアクティブがいずれかの値に一致すれば OK
  (`.firebaserc` の projects マップ形式と対応。複数環境運用向け)

現在値の解決順は firebase-tools 本体 (lib/command.js applyRC) に合わせる:

1. `firebase use` (非 TTY) が 1 行で出力する**解決済み project ID**。
   `firebase use <alias|project>` の切替先は configstore (activeProjects) にしか
   保存されず、`.firebaserc` は `--add` / `--alias` 時しか更新されない。
   つまり切替後の現在値を知っているのは CLI と configstore だけ。
   CLI の cwd は `firebase.json` を親方向に探した project root (無ければ
   project_dir) に固定し、プロセスの cwd を継承しない (2. の起点と同じ)。
2. CLI から取れないとき (PATH に無い / 実行不可 / 非ゼロ終了 / 出力が空 / 複数行
   ヘルプ) は、CLI と同じローカル設定ファイルから同じ規則で解決する:
   `firebase.json` を親方向に探した project root (無ければ project_dir) を起点に、
   configstore の activeProjects (親方向に探索) を `.firebaserc` の alias で解決
   (project root は project_dir の symlink を解いた実体のパスから探す。Node の
   `process.cwd()` と同じで、configstore も論理パスのキーは見ない。v0.26.1)
   → 無ければ `.firebaserc` の alias が 1 つならその値 → `default`。
   configstore を読むのは、`npx firebase ...` 等で hook の PATH に `firebase` が
   無い環境でも `firebase use` の切替を見落とさないため (`.firebaserc` だけを
   読むと default のまま照合して false-allow になる)。`.firebaserc` を firebase-tools と
   同じ内容に読めると確かめられないとき (`_read_firebaserc`) は解決しない (取得不可)。
3. CLI が timeout したときは fallback せず専用メッセージで deny する
   (fail-closed。他 service の timeout と同じ扱い)。

コマンドの `--config` / `-c` は project root を指定したファイルのあるディレクトリに移す
(firebase-tools の detectProjectRoot と同じ。相対パスは、コマンドが走るディレクトリ (Bash の作業
ディレクトリ + コマンド中の `cd`) の実体のパスから解決する。`resolve_context`。v0.29.3)。1. の cwd と 2. の起点はそこになる。2. の configstore は、そのパスの
親方向だけを探す (そのパスの symlink は解かない。firebase-tools と同じ)。
"""
from __future__ import annotations

import json
import os
import re
import shlex
import shutil
import subprocess
from pathlib import Path

from core import budget, cli_config, cli_options, shell_word

try:
    import fcntl
except ImportError:  # pragma: no cover - Windows
    fcntl = None

# CLI 名の許容形。`\b` だとハイフン付き別コマンド全般を拾ってしまうので空白/終端に
# 限定するが、npm 経由の 2 つの正当な形は明示的に許可する:
# - `npx firebase-tools deploy` → wrapper 剥がし後 `firebase-tools deploy`
# - `npx firebase-tools@13.31.0 deploy` → 同 `firebase-tools@13.31.0 deploy`
#   (npx は `<pkg>@<version>` で版を固定でき、CI や再現手順で頻出する)
# `@<version>` を許可しないと lookahead が `@` で失敗し、**検証対象から丸ごと
# 外れる** (v0.9.0 開発中に実際に作り込んだ退行)。PATTERNS / READONLY /
# STATE_CHANGING / self-remediation の全てで同じ prefix を使うこと — 片方だけ
# 許可すると `npx firebase-tools@13 login` が切替として認識されず成功 cache が残る。
_CLI = r"firebase(?:-tools)?(?:@\S+)?"
PATTERNS = [rf"^{_CLI}(?=\s|$)"]
READONLY = [
    rf"^{_CLI}\s+use\s*$",
    # 認証操作 (login / login:ci / login:add / login:use / logout) は project を
    # 変更しない (OAuth token の取得・ローカル保存のみ。gh の SSH 鍵アップロードの
    # ようなリモート write は無い)。未ログインだと `firebase use` が requireAuth で
    # 失敗して現在値を CLI から取れず、login 自体が deny されるデッドロックになるため
    # 素通しする。
    rf"^{_CLI}\s+(login|logout)(:\S+)?\b",
    # 情報系 (バージョン / ヘルプ表示) はアカウント検証不要。
    rf"^{_CLI}\s+(--version|--help|version|help)\b",
]
# 認証情報を出力する形。READONLY / QUERY を取り消して WRITE 扱いにする。
# `login:ci` は CI 用の refresh token を stdout に出す (上の READONLY の
# `(login|logout)(:\S+)?` に当たって素通ししていた)。**期待外アカウントの token を
# 出しうる**ので検証対象に戻す。deny 文面が案内するのは `firebase login` (引数なし)
# だけなので remediation loop にはならない。
DISCLOSING = [
    (rf"^{_CLI}\s+login:ci(?=\s|$)", frozenset()),
]
# リモート read (資源を変更しない)。不一致でも deny せず警告のみで通す。
# **`use` は入れない** — 引数なしの `firebase use` は既に READONLY で、引数付きの
# `firebase use <alias>` はアクティブ project を切り替える STATE_CHANGING。
# QUERY にすると「期待値以外への切替」が deny から warn + allow に緩むため。
QUERY = [
    rf"^{_CLI}\s+(projects:list|apps:list|functions:list|hosting:sites:list)(?=\s|$)",
]
# アクティブ project (configstore の activeProjects) や認証状態を変えうるコマンド。
# dispatcher が検出すると firebase の成功 cache を破棄する。引数なしの `firebase use`
# は表示のみ (READONLY) で対象外。`use --clear` / `--add` / `--unalias` は含む。
STATE_CHANGING = [
    rf"^{_CLI}\s+use\s+\S",
    rf"^{_CLI}\s+(login|logout)\b",
]
# CLI 名直後に置ける global option (`firebase -P prod use ...`)。dispatcher が剥がした
# 形でも READONLY / STATE_CHANGING / self-remediation を判定する (core/cli_options.py)。
GLOBAL_OPTIONS_WITH_VALUE = frozenset({
    "--project", "-P", "--account", "--config", "-c", "--token",
})
GLOBAL_FLAGS = frozenset({"--debug", "--json", "--non-interactive", "--interactive"})
# 「どの project に対して実行するか」をコマンド側で指定する option (v0.9.0)。
# firebase-tools は `--project` / `-P` の値を `.firebaserc` の alias として解決し、
# 該当が無ければ project ID そのものとして使う (requireProject)。
# `--config` / `-c` (v0.18.0) は firebase.json を名指しし、firebase-tools はそのファイルの
# あるディレクトリを project root にする (detectProjectRoot の configPath)。読む
# `.firebaserc` と、configstore の切替先を探す起点がそこに移るので、照合先を変える option
# として扱う (verify() の `context["config"]`)。
CONTEXT_OPTIONS = {
    "--project": "project",
    "-P": "project",
    "--config": "config",
    "-c": "config",
}
# CLI がどの project / アカウントで動くかを決める env (成功 cache のキーに含める。
# services/__init__.py の IDENTITY_ENV_* 契約)。project を選ぶ env は firebase-tools に
# 無い (公式 docs に記載なし) ので、アクティブ project を記録する configstore の場所
# (`XDG_CONFIG_HOME` / `HOME`) と、認証を差し替える env を拾う。
IDENTITY_ENV_VARS = frozenset(
    {"XDG_CONFIG_HOME", "HOME", "FIREBASE_TOKEN", "GOOGLE_APPLICATION_CREDENTIALS"}
)
IDENTITY_ENV_PREFIXES: tuple[str, ...] = ()
ACCOUNT_KEY = "firebase"

# deny 文面で案内する remediation コマンド (引数付きの実コマンド形) の正規表現。
# dispatcher は verify() の返り値にこれが一致するときだけ「単独で実行せよ」の注記を
# 付ける。コマンド名だけの言及 (「firebase use がタイムアウトしました」等の診断文) や
# インストール案内・設定ファイルの型不正には一致させない。
# `--config` 付きのコマンドの deny は、同じ `--config` を CLI 名の直後に置いた切替を案内する
# (v0.27.0。`_config_use_prefix`)。
REMEDIATION_PATTERNS = (
    r"firebase use\s+[A-Za-z0-9_.<>-]+",
    r"firebase --config \S+ use\s+[A-Za-z0-9_.<>-]+",
    r"firebase login\b",
)
SETUP_HINT = (
    'Firebase 最小例: {"firebase": "my-project-id"}。'
    "firebase use で現在値を確認可。"
    '複数 alias: {"firebase": {"default":"proj-dev","prod":"proj-prod"}}'
)
# builder (scripts/accounts_builder.py) の書込前スキーマ検証が参照する契約。
# alias 名は任意の文字列を許すため DICT_ALLOWED_KEYS は宣言しない
# (builder 側は getattr の既定値 None を「キー制限なし」と解釈する)。
ACCEPTS_DICT = True
# 下の verify() は dict 期待値を `[v for v in expected.values() if isinstance(v, str)
# and v]` で filter し、**使えない値は falsy / truthy を問わず黙って捨てる**
# (1 つも残らないときだけ reject)。値の形を理由に deny することが無いので、
# builder も個々の値の型では reject しない → "none"。
DICT_VALUE_CHECK = "none"
# SCALAR_EQUIVALENT_DICT_KEY は**宣言しない**。firebase の dict キーは
# `.firebaserc` の alias 名で、verify() の照合 (`current in valid`) は値だけを見て
# キーを一切読まない — つまり「scalar と等価になる特定のキー」が存在しない。
# 一方 alias 名は is_self_remediation が `firebase use <alias>` の対象として受理する
# 情報を持つため、dict → scalar の畳み込みは情報を落とす。builder はキー未宣言の
# service の scalar/dict 混在を conflict (手動解決) に倒す。
TIMEOUT_REASON = (
    "Firebase: firebase use がタイムアウトしました。"
    "再試行するか、ネットワーク接続を確認してください。"
)


def _from_cli(root: str, env=None, config: str | None = None) -> tuple[str, str | None]:
    """`firebase use` (非 TTY) を実行し (project_id, error) を返す。

    非 TTY の `firebase use` はアクティブ project があれば解決済み project ID を
    1 行で出力し、無ければ非ゼロ終了する (stdout は空)。project_id は
    「終了コード 0 かつ単一行・単一トークン」のときだけ採用し、それ以外
    (CLI 未検出 / 実行不可 (権限・形式不正等の OSError) / 非ゼロ終了 / 空 /
    複数行ヘルプ) は "" を返す (呼び出し側がローカル設定に fallback する)。
    timeout だけは error に専用メッセージを入れて返す (fallback しない)。

    cwd は project root (`_project_root(project_dir)` = firebase.json のある root、無ければ
    project_dir。`--config` 付きのコマンドではそのファイルのあるディレクトリ) に固定し、
    ローカル設定 fallback と解決の起点を揃える。hook / builder プロセスの cwd を継承すると、
    builder を project_dir の外から起動したときに無関係なディレクトリの project を報告・
    書込しうる。root が存在しなければ cwd 指定で OSError になり、CLI 不可として扱う。

    config (`--config` の絶対パス) があれば同じ option を付ける。ファイル名が firebase.json
    でなくても、CLI がコマンドと同じディレクトリを project root にするため (付けないと
    root から親方向に firebase.json を探し直す)。
    """
    argv = ["firebase", "use"]
    if config is not None:
        argv += ["--config", config]
    try:
        result = subprocess.run(
            argv,
            capture_output=True,
            text=True,
            timeout=budget.call_timeout(10),
            env=env,
            cwd=root,
        )
    except subprocess.TimeoutExpired:
        return "", TIMEOUT_REASON
    except OSError:
        # FileNotFoundError / PermissionError / "Exec format error" / cwd 不在等。
        # 例外を漏らすと hook が異常終了して無音 fail-open になる。
        return "", None
    if result.returncode != 0:
        return "", None
    out = result.stdout.strip()
    if not out:
        return "", None
    # 単一行・単一トークン以外は project ID とみなさない (ヘルプ末尾の
    # "folder." 等の誤検出を防ぐ)。
    lines = out.splitlines()
    if len(lines) != 1:
        return "", None
    tokens = lines[0].split()
    if len(tokens) != 1:
        return "", None
    return tokens[0], None


def _project_root(project_dir: str) -> str:
    """firebase-tools の detectProjectRoot と同じく、`firebase.json` を親方向に探す。

    見つかればそのディレクトリ、無ければ project_dir (CLI は cwd) を返す。
    `.firebaserc` (loadRC) と configstore 探索の起点として使う。

    起点は project_dir の symlink を解いた実体のパス: firebase-tools は Node の
    `process.cwd()` (実体のパス) から探す。論理パス (`CLAUDE_PROJECT_DIR` が symlink を通る
    とき) から探すと、firebase-tools が見ない親ディレクトリの firebase.json や、configstore の
    論理パスのキー (symlink を通る `--config` で `firebase use` したときに書かれる) を拾い、
    firebase-tools と別の project で照合して allow しうる (v0.26.1)。
    """
    start = os.path.realpath(project_dir)
    cur = start
    while True:
        if os.path.isfile(os.path.join(cur, "firebase.json")):
            return cur
        parent = os.path.dirname(cur)
        if parent == cur:
            return start
        cur = parent


def _config_file(project_dir: str, config: str) -> str | None:
    """`--config <config>` が指す firebase.json の絶対パス。ファイルが見つからなければ None。

    firebase-tools (detectProjectRoot) は config を作業ディレクトリから解決し
    (`path.resolve(cwd, config)`)、そのファイルのあるディレクトリを project root にする。
    ファイルが無ければコマンドを始めずにエラーで終わる。hook はコマンドの作業ディレクトリを
    知らないので、このモジュールの他の箇所 (`_project_root`) と同じく project_dir を CLI の
    作業ディレクトリとみなす。symlink は解いた実体のパスから解決する (`_project_root` と同じ): Node の
    `process.cwd()` は実体のパスを返すので、論理パスから解決すると root が論理パスになり、CLI に
    渡す `--config` で configstore の切替先 (`firebase use` が実体のパスで記録したもの) を引き
    当て損ねる。絶対パスの config は join で前半が捨てられ、そのまま使われる (Node と同じ)。
    見つからなければ (シェルが展開する `~` など)、呼び出し側は
    「どの project で動くかを確かめられない」として deny する。

    dispatcher 経由の照合では、相対パスの config は `resolve_context` がコマンドの走る
    ディレクトリ (Bash の作業ディレクトリ + コマンド中の `cd`) で絶対パスにしてから渡す
    (v0.29.3)。ここで project_dir から解決するのは、`resolve_context` を通らない呼び出し
    (verify() を直接呼ぶ経路) だけ。
    """
    path = os.path.abspath(os.path.join(os.path.realpath(project_dir), config))
    return path if os.path.isfile(path) else None


# `resolve_context` が None を返したときの文 (dispatcher が tier に合わせた結びを足す)。
UNRESOLVED_CONTEXT = (
    "Firebase: 相対パスの --config がどのディレクトリから開かれるかを決められないため "
    "(別々のディレクトリで走る複数のコマンドが使っている、括弧・条件・パイプ・背景実行の中の cd と"
    "同じコマンドにある、または作業ディレクトリを変える sudo の option の中で走る)、どの firebase.json"
    "で照合するかを決められません。絶対パスで指定するか、ディレクトリごとにコマンドを分けて実行して"
    "ください。"
)


def resolve_context(context, directories, env, base=None) -> dict | None:
    """相対パスの `--config` を、コマンドが走るディレクトリで絶対パスにした context を返す (v0.29.3)。

    firebase-tools は `path.resolve(process.cwd(), config)` で config を開く。0.29.2 までの hook は
    project_dir から解決し、`cd sub && firebase --config firebase.json deploy` を `sub/firebase.json`
    ではなく起動側の firebase.json で照合した。

    - directories は target のセグメントが走るディレクトリ (dispatcher が `cd` を追ったもの)。
      ディレクトリは実体のパス (`_physical_dir`。getcwd と同じ綴り) にしてから連結し、`..` は字句的に畳む
      (`_config_file` と同じ。Node の `process.cwd()` は実体のパスで、`path.resolve` は `..` を
      字句的に畳む)。verify() は絶対パスの config をそのまま使う
    - 相対パスが無ければ context をそのまま返す (`cd` の有無で照合も cache も変えない)
    - 相対パスがあるのに、ディレクトリが 1 つに決まらなければ None (dispatcher が止める)
    - env / base は使わない (kubectl と同じ呼び出し形にそろえるための引数)
    """
    ctx = dict(context or {})
    config = ctx.get("config")
    if not isinstance(config, str) or config == "" or os.path.isabs(config):
        return ctx
    if len(directories) != 1:
        return None
    (directory,) = directories
    if not isinstance(directory, str):
        return None
    ctx["config"] = os.path.abspath(os.path.join(_physical_dir(directory), config))
    return ctx


def _physical_dir(directory: str) -> str:
    """作業ディレクトリの実体のパス。firebase-tools の `process.cwd()` (getcwd) と同じ綴りにする。

    `os.path.realpath` は symlink を解くが、大文字小文字を区別しない FS で `cd SUB` した名前の
    綴りはそのまま残す。getcwd はディスク上の綴り (`sub`) を返し、firebase-tools は configstore の
    切替先をその綴りのパスで記録・検索する (文字列の一致)。綴りが違うと、hook の CLI の無いときの
    解決 (`_from_configstore`) が `sub` の切替先を見落として親の切替先で照合しうる。
    macOS は `F_GETPATH` でディスク上の綴りを得る (getcwd と同じ仕組み)。得られなければ realpath。
    """
    real = os.path.realpath(directory)
    getpath = getattr(fcntl, "F_GETPATH", None) if fcntl is not None else None
    if getpath is None or not os.path.isdir(real):
        return real
    try:
        fd = os.open(real, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | os.O_NONBLOCK)
    except OSError:
        return real
    try:
        raw = fcntl.fcntl(fd, getpath, bytes(1024))  # MAXPATHLEN
    except OSError:
        return real
    finally:
        os.close(fd)
    path = os.fsdecode(raw.split(b"\0", 1)[0])
    return path if os.path.isabs(path) else real


def _reject_constant(name: str):
    """`json.loads` の parse_constant: `NaN` / `Infinity` / `-Infinity` を拒否する (JSON.parse と同じ)。"""
    raise ValueError(f"JSON に無い値: {name}")


# firebase-tools と同じ内容に読めると確かめられない `.firebaserc` の、内容の主な条件
# (`_read_firebaserc` が None を返す条件)。網羅ではないので「など」で終える: Python の json が
# 読めない形には、上限が Python の版と設定で変わるもの (桁の多すぎる整数) もあり、並べない。
# ファイル自体を読めないときも None になるが、内容の条件ではないので並べない。pin-env の
# 「固定できません」と verify() の `--project` の deny が同じ文で示す (「…に当たる」で受ける)。
# 判定は保守的で、厳密な JSON でも文字列の中に `//` (URL など) があるだけで弾く。
FIREBASERC_UNCONFIRMED_CONDITIONS = (
    "UTF-8 でない・大きすぎる (256 KiB を超える)・U+FEFF がある・// か /* がある (文字列の中の URL なども含む)・"
    "JSON として読めない (NaN など JSON に無い値・構文の誤り・深い入れ子)・"
    "projects がオブジェクトでないか文字列でない値を持つ、など"
)


def _read_firebaserc(root: str) -> dict[str, str] | None:
    """`root/.firebaserc` の projects マップ (alias → project ID)。

    firebase-tools と同じ内容に読めると確かめられたときだけ返す (ファイルが無い (stat できない
    ときも)・トップレベルがオブジェクトでない・`projects` が無いときは空 dict。firebase-tools も
    alias 0 件)。
    確かめられなければ None。`.firebaserc` を読むのはこの関数だけで、呼び出し側は
    1 回の読み込みの結果を判定にも解決にも使う (別々に読むと、入れ子の深さの境目で片方だけ
    RecursionError になり、「同じに読める」と言った内容と違う内容で解決しうる)。

    firebase-tools は `.firebaserc` を cjson で読む: ファイル中のすべての U+FEFF を除き、
    `//` / `/* */` のコメントを除いてから JSON.parse する (不正な UTF-8 は置換文字になり、
    `NaN` 等があると JSON.parse が失敗して alias 0 件になる)。厳密な JSON (`json.loads`) で
    読むと、コメント・先頭の U+FEFF・UTF-8 でないバイトのあるファイルでは alias を 0 件と読み、
    alias のキーの中の U+FEFF は別のキーと読み、`NaN` のあるファイルでは firebase-tools が
    読まない alias を読む。どれも alias の行き先の予測が食い違う。

    判定は保守的: UTF-8 として読めない・U+FEFF を含む・`//` か `/*` を含む (文字列の中でも)・
    厳密な JSON として読めない (入れ子が深すぎて RecursionError になるときも、桁の多すぎる整数が
    Python の上限 (版と設定で変わる) で ValueError になるときも)・`projects` が
    オブジェクトでないか文字列でない値を持つ、のどれかなら None (cjson のコメント除去は
    再現しない)。どれでもなければ、cjson の前処理は何も変えず、JSON.parse と `json.loads` は
    同じ内容を返す。firebase-tools の alias の解決 (`projects[alias] || alias`) は文字列でない
    値もそのまま行き先に使うが、値が文字列以外のときは None にするので、解決まで同じ (違うのは、
    JavaScript のオブジェクトが継承するプロパティ名 (`constructor` など) を firebase-tools
    だけが alias と読むことだけ)。空文字の値も返す (`||` で偽になる値。解決は `_resolve_alias`、
    alias の数は firebase-tools と同じく空文字の alias も数える)。
    """
    path = Path(root) / ".firebaserc"
    # `os.path.isfile` を使う: pathlib の `Path.is_file()` は Python 3.13 まで、ENOENT など以外の
    # OSError (長すぎる名前を指す symlink の ENAMETOOLONG・EACCES) をそのまま投げ、例外が hook の
    # 外まで抜けて検証をスキップしていた。stat できないファイルは無いものとして扱う (firebase-tools
    # も同じ。alias 0 件)。
    if not os.path.isfile(path):
        return {}
    try:
        # 大きさの上限は parse より先に確かめる (`cli_config.read_bounded_text`): Python 3.9 は
        # 大きな整数の parse が桁数の二乗の時間で、hook の timeout を超えると検証が素通しになる。
        text = cli_config.read_bounded_text(path)
    except (OSError, ValueError):
        return None
    if "\ufeff" in text or "//" in text or "/*" in text:
        return None
    try:
        data = json.loads(text, parse_constant=_reject_constant)
    except (ValueError, RecursionError):
        return None
    # トップレベルがオブジェクトでなければ、firebase-tools は既定の `projects: {}` のまま
    # (`{ projects: {}, ...data }`)。`projects` の無いオブジェクトも同じ。
    if not isinstance(data, dict) or "projects" not in data:
        return {}
    # firebase-tools の resolveAlias は `projects[alias] || alias` なので、真になる非文字列
    # (配列・数値・true・オブジェクト) も alias として解決する。文字列以外を捨てて読むと
    # 食い違う。`projects` がオブジェクトでない (null・配列・文字列) ときも、firebase-tools は
    # 添字で引くので食い違いうる。どれも形を単純に言える側 (None) に倒す。
    projects = data["projects"]
    if not isinstance(projects, dict) or any(
        not isinstance(value, str) for value in projects.values()
    ):
        return None
    return projects


def _resolve_alias(projects: dict[str, str], target: str) -> str:
    """firebase-tools の resolveAlias (`projects[alias] || alias`) と同じ解決。

    alias にあればその値、無いか空文字なら target そのもの (project ID として扱う)。
    """
    return projects.get(target) or target


def firebaserc_reads_like_cli(project_dir: str) -> bool:
    """`.firebaserc` を、このモジュールと firebase-tools が同じ内容に読めるか (無ければ True)。

    条件は `_read_firebaserc` を参照。builder の `pin-env` が `firebase use` を案内する前に
    使う。hook の検証 (verify() の `--project` の照合と、CLI から現在値を取れないときの
    ローカル設定の解決) は `_read_firebaserc` を直接使い、同じ読み方で確かめられなければ
    行き先を確かめられないとして deny する。
    """
    return _read_firebaserc(_project_root(project_dir)) is not None


def resolve_target(project_dir: str, target: str) -> str | None:
    """`firebase use <target>` / `--project <target>` が指す project ID。

    firebase-tools と同じく、target を `.firebaserc` の alias として先に解決し、alias に
    無ければ project ID そのものとして扱う (`.firebaserc` は `firebase.json` を親方向に
    探した project root から読む)。`.firebaserc` を firebase-tools と同じ内容に読めると
    確かめられなければ None (行き先を言えない)。builder の `pin-env` が案内する
    `firebase use` の行き先の確認に使う (verify() の `--project` の照合も同じ規則)。
    """
    projects = _read_firebaserc(_project_root(project_dir))
    if projects is None:
        return None
    return _resolve_alias(projects, target)


def _configstore_path(env=None) -> Path | None:
    """firebase-tools の configstore (`$XDG_CONFIG_HOME` または `~/.config` 配下)。

    env (行頭インライン env をマージした CLI 用 env) が渡されたときはその env だけを
    見て CLI と同じ解釈にする。XDG_CONFIG_HOME も HOME も無ければ None。
    """
    if env is None:
        base = os.environ.get("XDG_CONFIG_HOME")
        if not base:
            home = os.environ.get("HOME") or str(Path.home())
            base = os.path.join(home, ".config")
    else:
        base = env.get("XDG_CONFIG_HOME")
        if not base:
            home = env.get("HOME")
            if not home:
                return None
            base = os.path.join(home, ".config")
    return Path(base) / "configstore" / "firebase-tools.json"


def _from_configstore(root: str, env=None) -> str | None:
    """configstore の activeProjects から `firebase use` の切替先 (alias または project ID) を返す。

    切替先が無いときは ""。configstore が大きすぎる (`cli_config.MAX_FILE_BYTES` を超える) ときは
    None (切替先の有無を確かめられない)。"" にすると、`firebase use` で別の project に切り替えて
    いても `.firebaserc` の `default` で照合して allow してしまう (v0.25.0)。読めない・壊れた
    configstore は従来どおり ""。FIFO も読めないのと同じで、開いても読まずに ""
    (`cli_config.read_bounded_text`。0.36.2 までは書き手のいない FIFO で読みが止まり、hook timeout で
    検証が飛んでいた。v0.36.3)。

    firebase-tools の configstoreProject と同じく root から親方向にだけ探索する。このファイルには
    認証トークンも含まれるため、JSON として読んだ後 activeProjects 以外は使わず、内容をメッセージに
    出さない。

    root は firebase-tools の projectRoot そのもの: `--config` の無いコマンドでは実体のパスから
    探した root (`_project_root`)、`--config` 付きのコマンドではそのファイルのあるディレクトリ
    (`path.resolve(cwd, config)` の dirname。symlink を解かない)。root と別のパス (論理パスや、
    root の symlink を解いたパス) でも探すと、firebase-tools が見ない切替先を拾い、別の project で
    照合して allow しうる (`--config` 付きは v0.18.0、`--config` の無いコマンドは v0.26.1 で、
    もう一方のパスで探すのをやめた)。
    """
    try:
        path = _configstore_path(env)
        if path is None:
            return ""
        data = json.loads(cli_config.read_bounded_text(path))
    except cli_config.FileTooLargeError:
        return None
    except (ValueError, OSError, RuntimeError):
        return ""
    active = data.get("activeProjects") if isinstance(data, dict) else None
    if not isinstance(active, dict):
        return ""
    cur = os.path.abspath(root)
    while True:
        value = active.get(cur)
        if isinstance(value, str) and value:
            return value
        parent = os.path.dirname(cur)
        if parent == cur:
            return ""
        cur = parent


def _cjson_decomment(text: str) -> str:
    """cjson 0.3.3 の `decomment` と同じ規則でコメントを除いた文字列。

    `_firebase_json_blocks_local` が「cjson の前処理が何も変えないか」を確かめるためだけに
    使う (除いた結果で JSON を読むことはしない)。cjson の文字列の追跡は、直前の 1 文字が
    `\\` の `"` を常に「エスケープされた引用符」とみなす (`"x\\\\"` の閉じ引用符を見落とす)。
    厳密な JSON でもこの食い違いで文字列の外と見なした `//` / `/*` を除くことがあるので、
    同じ追跡を再現して比べる。
    """
    out: list[str] = []
    in_string = False
    in_comment: int | bool = False
    i = 0
    n = len(text)
    while i < n:
        cur = text[i]
        nxt = text[i + 1] if i + 1 < n else ""
        if not in_comment and cur == '"' and (text[i - 1] if i > 0 else "") != "\\":
            in_string = not in_string
        if not in_string:
            if not in_comment and cur + nxt == "//":
                i += 1
                in_comment = 1
            elif in_comment == 1 and cur == "\n":
                in_comment = False
            elif not in_comment and cur + nxt == "/*":
                i += 1
                in_comment = 2
                cur = ""
            elif in_comment == 2 and cur + nxt == "*/":
                i += 1
                in_comment = False
                cur = ""
            if in_comment:
                cur = ""
        out.append(cur)
        i += 1
    return "".join(out)


def _firebase_json_blocks_local(path: str) -> bool:
    """firebase.json (`path`) が、ローカル設定からの解決を止める形か。

    firebase-tools の applyRC は、configstore の切替先が無いとき、`.firebaserc` の alias より
    先に firebase.json の旧形式キー `"firebase"` (config.defaults.project) を使う。この規則
    (値を alias として解決するか等) は再現せず、次のどれかなら True (解決しない) を返す:

    - トップレベルのオブジェクトに `"firebase"` キーがある (値に関わらず)
    - firebase-tools と同じ内容に読めると確かめられない: 読めない・UTF-8 でない・U+FEFF を
      含む (cjson はすべての U+FEFF を除くので、キーの中の U+FEFF で別のキーに読める)・
      cjson のコメント除去が何かを除く (コメントがある・cjson の文字列の追跡が外れる)・厳密な
      JSON として読めない (NaN など JSON に無い値・構文の誤り・深い入れ子)

    ファイルが無い (通常のファイルでない) ときと空 (0 バイト) のときは False: firebase-tools も
    設定なし・`{}` として読み、旧形式キーは無い。
    """
    if not os.path.isfile(path):
        return False
    try:
        text = cli_config.read_bounded_text(Path(path))
    except (OSError, ValueError):
        # 読めない・UTF-8 でない・大きすぎる (parse の前に弾く。`_read_firebaserc` と同じ)。
        return True
    if not text:
        return False
    if "\ufeff" in text:
        return True
    if ("//" in text or "/*" in text) and _cjson_decomment(text) != text:
        return True
    try:
        data = json.loads(text, parse_constant=_reject_constant)
    except (ValueError, RecursionError):
        return True
    return isinstance(data, dict) and "firebase" in data


def _from_local(root: str, env=None, config_file: str | None = None) -> str:
    """`_from_local_detail` の現在値だけ (解決しなかった理由は要らない呼び出し用)。"""
    return _from_local_detail(root, env, config_file)[0]


def _from_local_detail(
    root: str, env=None, config_file: str | None = None
) -> tuple[str, bool]:
    """`(現在値, .firebaserc を確かめられず解決を止めたか)`。後者は deny の文面にだけ使う。

    CLI が答えられないとき、firebase-tools と同じローカル設定から現在値を解決する。

    applyRC と同じ順: configstore の切替先を `.firebaserc` の alias で解決
    (alias に無ければ project ID そのもの) → alias が 1 つならその値 → `default`。
    root は project root (`firebase.json` のある root、無ければ project_dir。`--config` 付きの
    コマンドではそのファイルのあるディレクトリ)。config_file は `--config` のファイルの絶対パス
    (`--config` 付きのコマンドのとき)。configstore はどちらも root から探す (`_from_configstore`)。

    `.firebaserc` を firebase-tools と同じ内容に読めると確かめられなければ "" (解決しない)。
    alias の行き先を取り違えると、firebase-tools と違う project を現在値として照合してしまう。
    firebase.json (`--config` のファイル、無ければ root の firebase.json) が旧形式キー
    `"firebase"` を持つか、その有無を確かめられないときも "" (`_firebase_json_blocks_local`。
    v0.20.0)。firebase-tools は configstore の切替先が無いときそのキーの project で動く。
    configstore が大きすぎて切替先の有無を確かめられないときも "" (v0.25.0)。
    呼び出し側は現在値を取得できないとして deny する。
    """
    config_path = config_file if config_file is not None else os.path.join(root, "firebase.json")
    if _firebase_json_blocks_local(config_path):
        return "", False
    projects = _read_firebaserc(root)
    if projects is None:
        return "", True
    switched = _from_configstore(root, env)
    if switched is None:
        # configstore が大きすぎて切替先の有無を確かめられない (v0.25.0)
        return "", False
    if switched:
        return _resolve_alias(projects, switched), False
    if len(projects) == 1:
        return next(iter(projects.values())), False
    return projects.get("default") or "", False


def _resolve(root: str, env=None, config: str | None = None) -> tuple[str, str | None]:
    """現在の Firebase project ID を (current, error) で返す。

    解決順は `firebase use` → ローカル設定 (モジュール docstring 参照)。root と config は
    `_from_cli` を参照。error は CLI timeout のときだけ非 None で、その場合 current は ""
    (fallback しない)。
    """
    current, err = _from_cli(root, env, config)
    if err:
        return "", err
    if current:
        return current, None
    return _from_local(root, env, config_file=config), None


# プロジェクトごとの固定 (v0.19.0)。firebase-tools は `firebase use` の切替先を
# project root (firebase.json のあるディレクトリ) ごとに記録する (公式の project root 単位の仕組み)。期待値が未登録でも、その
# project root で切替先が記録されていれば dispatcher は止めない。commit される
# `.firebaserc` の `default` は数えない (チームで共有するファイルで、利用者がその
# ディレクトリで選んだ値ではない。数えると firebase のほぼ全リポジトリで未登録の
# deploy が通る)。
PIN_HINT = (
    "Firebase: project を project root (firebase.json のあるディレクトリ) ごとに固定するには、"
    "そこで firebase use <alias または project ID> を 1 回実行してください "
    "(/cloud-account-guard:project-accounts)。"
    "--config / -c 付きのコマンドは、そのファイルのあるディレクトリが project root です "
    "(同じ --config を付けて firebase --config <file> use <alias> を実行すると固定できます)。"
    "固定済みでも、コマンドの --project / -P が固定と違う値を指すと固定とみなされません。"
    "その option を外すか、固定と同じ値にしてください。"
    "sudo の後ろでは、記録を探す場所を決める環境変数 (XDG_CONFIG_HOME / HOME) を sudo が変えうるので、"
    "sudo -E か sudo --preserve-env=<その環境変数の名前> を付けるか、sudo の引数でその環境変数を渡さないと"
    "固定とみなされません。"
)

# 固定がディレクトリ (project root) ごとに決まる (v0.29.3)。dispatcher は target が走りうる全部の
# ディレクトリで `is_pinned` を確かめ、決められないディレクトリがあれば固定されていない側に倒す。
# 宣言の無い service (aws / gcloud の環境変数の固定) はディレクトリを見ない。
PIN_DEPENDS_ON_DIR = True
# 固定の判定に、候補コマンドの context option (`--config` (v0.29.4) と `--project` / `-P` (v0.36.6)) を使う。
# 宣言した service にだけ dispatcher が `context=` を渡す (aws / gcloud も v0.36.6 から宣言する)。
PIN_USES_CONTEXT = True


def _pin_root(project_dir: str, context=None) -> str:
    """固定の判定で configstore を探す起点 (firebase-tools の projectRoot)。

    `--config` 付きのコマンドでは、firebase-tools は project root を `--config` のファイルのある
    ディレクトリにする (verify() と同じ)。相対パスは project_dir (dispatcher が渡す、そのコマンドが
    走るディレクトリ) の実体のパス (`_physical_dir`。getcwd と同じ綴り) から、`..` を字句的に畳んで
    解決する (`resolve_context` と同じ)。絶対パスは join で前半が捨てられ、symlink を解かずにそのまま
    使う (firebase-tools は `path.resolve` の結果の dirname で切替先を探す)。

    ファイルが見つからないなど決められないときは、0.29.3 までと同じ起点 (`_project_root`) で
    判定する。決められないことを理由に「固定されていない」側 (未登録の deny) には倒さない
    (不一致が確定したときだけ deny する方針。ファイルが無ければ firebase-tools 自身がコマンドを
    始めずに失敗する)。
    """
    config = (context or {}).get("config")
    if isinstance(config, str) and config:
        path = os.path.abspath(os.path.join(_physical_dir(project_dir), config))
        if os.path.isfile(path):
            return os.path.dirname(path)
    return _project_root(project_dir)


def is_pinned(env, project_dir: str, context=None) -> bool:
    """その project root で `firebase use` の切替先が記録されているか (期待値が未登録のときの判定)。

    firebase-tools と同じく project root から親方向に configstore を探す。CLI は呼ばない。
    context に `--config` があれば、そのファイルのあるディレクトリを project root にする (`_pin_root`。
    0.29.3 までは `--config` を見ず、走るディレクトリの記録で固定とみなしていた)。

    context の `--project` / `-P` が記録と違う project を指すコマンドは固定されていない (v0.36.6。
    0.36.5 までは見ず、`firebase --project other deploy` を記録の固定で通した)。firebase-tools は
    `--project` を記録より優先し、どちらも `.firebaserc` の alias として解決する (`_resolve_alias`)。
    記録と同じ名前か、同じ project に解決される名前なら固定のまま。`.firebaserc` を firebase-tools と
    同じ内容に読めると確かめられないとき (`_read_firebaserc` が None) は、違う project と確定しないので
    固定のまま。値を静的に読めない `--project` と短い option の結合形 (`-jP x`) も context に値が
    入らないので固定のまま。
    """
    root = _pin_root(project_dir, context)
    recorded = _from_configstore(root, env)
    if not recorded:
        return False
    project = (context or {}).get("project")
    if project is None:
        return True
    projects = _read_firebaserc(root)
    if projects is None:
        return True
    return _resolve_alias(projects, project) == _resolve_alias(projects, recorded)


# emulator を起動するコマンド (v0.36.13。`is_demo_emulator`)。
_EMULATORS_RE = re.compile(rf"^{_CLI}\s+emulators:(start|exec)(?=\s|$)")
# emulator 専用の project の接頭辞 (firebase-tools の demo project。この接頭辞の project では emulator が実在の
# project の資源に触れない)。
DEMO_PROJECT_PREFIX = "demo-"
# `emulators:exec` の引数の語に現れたら照合の外に出さない CLI 名 (`core/command_parser.py` の `_BIN_RUNNER_NAMES` と
# 同じ。一致は tests/test_firebase_demo_emulators.py が確かめる)。前後が英数字と `_` でなければ語の一部でも当たる
# (`npx firebase-tools` / `./bin/aws`)。
_EXEC_SCRIPT_CLI_RE = re.compile(
    r"(?<![A-Za-z0-9_])(?:gh|firebase|aws|gcloud|kubectl|wrangler|cf)(?![A-Za-z0-9_])"
)
# `emulators:exec` の引数の語にあれば、スクリプトを起動するシェルが読む語を決められない文字 (展開・引用・`\`・glob・
# brace。閉じの `]` / `}` だけでは何も起きないので数えない)。
_EXEC_SCRIPT_UNREADABLE_CHARS = frozenset("$`'\"\\*?[{")


def _exec_args_plain(rest: str) -> bool:
    """`emulators:exec` の後ろ (`rest`) の語が、どれも照合する CLI 名と読めない文字を含まないか。

    firebase-tools は `emulators:exec <script>` の script をシェル (`spawn(script, {shell: true})`) で起動するが、hook の
    分解は script の中身を候補にしない (`firebase emulators:exec --project demo-x 'aws s3 rm ...'` の aws は照合されない。
    0.36.12 までは firebase の照合が、この形をまるごと止めていた)。script がどの語か (option の値か) は読まないので、
    後ろの語を全部見る。引用符を外した後に上の文字が残る語 (`a'w's` / `$CMD` / `a?s`) は、中のシェルがどの CLI を起動
    するかを決められないので、照合の外に出さない。
    """
    try:
        words = shlex.split(rest)
    except ValueError:
        return False
    return not any(
        _EXEC_SCRIPT_UNREADABLE_CHARS.intersection(word) or _EXEC_SCRIPT_CLI_RE.search(word)
        for word in words
    )


def is_demo_emulator(candidate: str, context, directory: str) -> bool:
    """`demo-` で始まる project を指す emulator の起動 (`firebase emulators:start` / `emulators:exec`) か (v0.36.13)。

    demo project は emulator 専用で、firebase-tools は実在の project の資源に触れない。0.36.12 までは emulators:* が
    tier の表に無く書き込み扱いで、期待値を登録した世界では `--project demo-x` が期待値と違うので deny、ディレクトリ
    単位の固定のある世界でも 0.36.6 から deny だった (固定と違う `--project` を固定とみなさない)。True なら
    dispatcher は照合の外に出す (照合も固定の判定もしない。起動したリポジトリの外の判定は残す)。

    candidate は CLI 名の直後の global option を剥がした形 (`firebase --project demo-x emulators:start` は
    `firebase emulators:start`)。context は候補の context option (`find_context_options` の結果。`--project` / `-P` の値は
    静的に読めたときだけ入り、最後の値が勝つ)。directory はコマンドが走るディレクトリ。次のどれかなら False (照合する側):
    - `--project` / `-P` が無いか、値を静的に読めない (`--project $P`)、短い option の結合形 (`-jP x`) がある
    - `--project` の値を、project root の `.firebaserc` の alias として解決した project が `demo-` で始まらない
      (firebase-tools は `--project` を先に alias として解決する。`"demo-x": "real"` の alias なら real で走る)。
      `.firebaserc` を firebase-tools と同じ内容に読めると確かめられない (`_read_firebaserc` が None)
    - `--config` のファイルが見つからない (project root を決められない。firebase-tools はコマンドを始めずに失敗する)
    - `emulators:exec` の後ろの語に、照合する CLI 名か、中のシェルが読む語を決められない文字がある (`_exec_args_plain`)
    """
    context = context or {}
    if cli_options.COMBINED_SHORT_KEY in context:
        return False
    project = context.get("project")
    if not isinstance(project, str) or not project:
        return False
    m = _EMULATORS_RE.match(candidate)
    if m is None:
        return False
    if m.group(1) == "exec" and not _exec_args_plain(candidate[m.end():]):
        return False
    config = context.get("config")
    if config is None:
        root = _project_root(directory)
    else:
        # 相対パスは走るディレクトリの実体のパスから解決する (`_pin_root` と同じ。見つからなければ照合する側)
        path = os.path.abspath(os.path.join(_physical_dir(directory), config))
        if not os.path.isfile(path):
            return False
        root = os.path.dirname(path)
    projects = _read_firebaserc(root)
    if projects is None:
        return False
    return _resolve_alias(projects, project).startswith(DEMO_PROJECT_PREFIX)


def get_active_account(project_dir: str) -> str | None:
    """現在アクティブな Firebase project ID を返す。取得不可 (timeout 含む) なら None。"""
    current, _err = _resolve(_project_root(project_dir))
    return current or None


def suggest_accounts_entry(project_dir: str) -> str | None:
    """accounts.local.json の "firebase" キーに書く値を提案する (現状は scalar のみ)。"""
    return get_active_account(project_dir)


# 期待値が案内するコマンドに入れられない形のとき (core/shell_word.py) の文。
# alias / project ID の許容形は builder の `pin-env` の `firebase use` と同じ
# (shell_word.NAME)。汎用の `UNSAFE` の文は `:` や `/` も許される記号に読めるので、firebase の
# 許容形 (`shell_word.NAME_RULE`) を添える (`期待=example.com:right-project。` の直後に置くと、
# `:` が許されるように読めた)。`UNSAFE` は部分文字列のまま残す (dispatcher の注記の判定)。
_CHECK_BY_HAND = (
    f'期待値は{shell_word.UNSAFE} ({shell_word.NAME_RULE})。'
    f'accounts.local.json の "{ACCOUNT_KEY}" を手で確認してください'
)
# `firebase use <x>` / `--project <x>` が期待した project に着く案内を出せないときの文。
# firebase-tools は x を `.firebaserc` の alias として先に解決するので、期待値の alias や project ID
# と同じ名前の alias が別の project を指していたり、alias が無かったり、`.firebaserc` を
# firebase-tools と同じ内容に読めると確かめられなかったりすると、案内どおりにしても期待した
# project にならず、同じ deny に戻る。コマンドの形では案内しない (REMEDIATION_PATTERNS に
# 当たらない文にする)。
_UNREACHABLE_BY_HAND = (
    ".firebaserc の alias の解決先が期待値と合わないか確かめられないため、期待値の名前を渡す"
    f'切り替えでは期待した project になりません。.firebaserc と accounts.local.json の "{ACCOUNT_KEY}"'
    " を手で確認してください"
)
# dict 期待値の一部の entry だけを案内行から省いたときに添える行。
_SKIPPED_LINE = (
    f"  (ほかの alias は、alias か project ID が{shell_word.UNSAFE}。"
    f'accounts.local.json の "{ACCOUNT_KEY}" を手で確認してください)'
)
# dict 期待値の一部の entry を、`.firebaserc` の解決先が合わないため案内行から省いたときに添える行。
_UNREACHABLE_LINE = (
    "  (ほかの alias は、.firebaserc の解決先が期待した project と合わないか確かめられないため"
    "案内していません。.firebaserc を手で確認してください)"
)
# `--project` の行き先を `.firebaserc` から確かめられないときの deny (v0.18.0)。先頭の文
# (`_PROJECT_FLAG_UNCONFIRMED_HEAD`) の後ろに期待値 (`期待=`) を示し、続けて
# `_PROJECT_FLAG_UNCONFIRMED` を置く (verify())。期待値の形の問題ではないので `_CHECK_BY_HAND` は
# 使わない。コマンドが指定した値は文面に出さない (検出コマンドの行に出る)。`--project` を外した
# コマンドは、`.firebaserc` を読む CLI 自身に現在値を聞いて照合する。ただし外すとコマンドの行き先が
# アクティブな project に変わる (指定していた project では動かない) ので、それを言う。`firebase use`
# の語は入れない (切替を案内したことになり、dispatcher の注記の判定にも当たる)。条件の列挙は網羅
# ではないので、締めの文も「当たらない形にすれば確かめられる」とは言い切らない (pin-env の文と
# 同じ)。
_PROJECT_FLAG_UNCONFIRMED_HEAD = "Firebase: --project の行き先を確かめられません"
_PROJECT_FLAG_UNCONFIRMED = (
    "firebase-tools は --project の値を"
    " .firebaserc の alias として先に解決しますが、.firebaserc を firebase-tools と同じ内容に"
    f"読めると確かめられません ({FIREBASERC_UNCONFIRMED_CONDITIONS}に当たる)。"
    "--project を外すと、コマンドはアクティブな project で動きます (意図した project が"
    "アクティブかを確かめてから外してください)。または .firebaserc をこれらに当たらない形に"
    "すると確かめられることがあります"
)
# CLI から現在の project を取れず、ローカルの設定 (.firebaserc) からも決められなかったとき、
# その原因が .firebaserc を確かめられないことにあるときの 1 文 (現在の project を取得できない
# deny の末尾に添える)。.firebaserc は利用者が直せるので、抜け道を示す。条件の列挙は網羅では
# ないので、締めも「当たらない形にすれば確かめられる」とは言い切らない。`firebase use` の語は
# 入れない (切替を案内したことになる)。
_FIREBASERC_UNCONFIRMED_LOCAL = (
    "\n.firebaserc を firebase-tools と同じ内容に読めると確かめられないため、ローカルの設定からも"
    f"現在の project を決められません ({FIREBASERC_UNCONFIRMED_CONDITIONS}に当たる)。"
    ".firebaserc をこれらに当たらない形にすると確かめられることがあります"
)
# `--config` / `-c` のファイルが見つからないときの deny (v0.18.0)。firebase-tools はファイルが
# 無ければコマンドを始めないが、hook の見立て (作業ディレクトリ = プロジェクトのディレクトリ) が
# 外れているだけなら、別のディレクトリの `.firebaserc` と project で動く。
_CONFIG_NOT_FOUND = (
    "Firebase: --config のファイルが見つからないため、どの project で動くかを確かめられません"
    " (firebase-tools はそのファイルのあるディレクトリの .firebaserc と、そこで選んだ project で"
    "動きます。hook は相対パスをプロジェクトのディレクトリから探します)。絶対パスか、"
    "プロジェクトのディレクトリからの相対パスで指定してください"
)
# `--config` / `-c` 付きのコマンドの deny で切替を案内する文 (v0.18.0)。firebase-tools は
# `firebase use` の切替先を project root ごとに記録し、`--config` 付きのコマンドはそのファイルの
# あるディレクトリから親方向に探した切替先で動く。そのディレクトリがプロジェクトのディレクトリと
# 別で、そこに切替先が記録されていると、プロジェクトのディレクトリで `firebase use <期待値>` を
# 打っても変わらない (その形で案内すると、案内どおりに切り替えても同じ deny を繰り返す)。
# そのためコマンドの形では案内しない (REMEDIATION_PATTERNS に当たらない文にする)。括弧の中は、
# そのファイルがプロジェクトのディレクトリにあるときも成り立つ文にする。この deny の先頭行に
# 示す値 (`現在=` と `期待=`) も示せる形のものだけにするので、dispatcher の「単独で実行」の注記は
# 付かない (`shell_word.shown` / `shell_word.shown_all`)。`--config` のパスが symlink を通るときは、
# そのディレクトリで切り替えても効かないことがある (firebase-tools は symlink を解かないパスで
# 探す。README の既知の制限)。
_SWITCH_IN_CONFIG_DIR = (
    "--config のファイルのあるディレクトリで、期待した project に切り替えてください"
    " (切替先は project root ごとに記録され、--config 付きのコマンドはそのファイルのあるディレクトリ"
    "から親へ探した切替先で動きます)"
)
# `--config` 付きのコマンドの deny と、`--project` の行き先を確かめられない deny で、期待値に
# 示せない値 (`shell_word.can_show`。0.20.0 までは許容形から外れる値) があるときに添える文
# (v0.18.0)。その値は文面に示さない (`期待=` では `shell_word.NOT_SHOWN`。不一致の deny も、
# 現在値を取得できない deny も同じ)。空白や改行を含む値 (示せない値) はどの
# project とも一致しないので、案内どおりにしても deny は続く。何を直せばよいかが文面から消えない
# よう、出所だけを言う。理由は言わない (これらの deny は期待値の形に関係なくコマンドの形で案内
# しないので、`_CHECK_BY_HAND` の言う理由は成り立たない)。REMEDIATION_PATTERNS にも
# `shell_word.UNSAFE` の文にも当たらない。
_EXPECTED_NOT_SHOWN = (
    f'表示していない期待値があります (accounts.local.json の "{ACCOUNT_KEY}" を確認してください)'
)


def _config_switch_guide(values) -> str:
    """`--config` 付きのコマンドの deny で、切替を案内する文 (コマンドの形をとらない)。

    `values` (期待値。dict なら有効な値の一覧) に示せない値があれば、出所を言う文
    (`_EXPECTED_NOT_SHOWN`) を添える。
    """
    if all(shell_word.can_show(value) for value in values):
        return _SWITCH_IN_CONFIG_DIR
    return f"{_SWITCH_IN_CONFIG_DIR}。{_EXPECTED_NOT_SHOWN}"


def _config_use_prefix(config_file: str) -> str | None:
    """`--config` 付きのコマンドの deny で案内する切替の前半 (`firebase --config <file> use`)。

    v0.27.0。`firebase use` に同じ `--config` を付けると、firebase-tools はそのファイルの
    あるディレクトリを project root にして切替先を記録するので、元のコマンドが探す切替先と
    同じ場所に書く。CLI 名の直後に置く形にする: firebase.json でない名前のファイル・symlink を
    通るパスでも効くのはこの形 (内部バックログの実測)。パスは `_config_file` が解決した絶対
    パス (firebase-tools の `path.resolve(process.cwd(), config)` と同じ。作業ディレクトリに
    依らない)。案内に使える形 (`shell_word.PATH`) でなければ None (呼び出し側は文で案内する)。
    この形は dispatcher が先頭の `--config` を global option として剥がし、self-remediation
    (`firebase use <期待値>`) として通す。
    """
    word = shell_word.arg(config_file, shell_word.PATH)
    if word is None:
        return None
    return f"firebase --config {word} use"


def _config_scalar_switch(expected: str, root: str, config_file: str) -> str | None:
    """scalar 期待値に対する `--config` 付きの切替コマンド。案内できなければ None。

    語の選び方は `--config` の無い deny と同じ (`_scalar_word`。`.firebaserc` は root =
    `--config` のファイルのあるディレクトリのもの)。None のとき呼び出し側は 0.18.0 からの文
    (`_config_switch_guide`) で案内する。
    """
    prefix = _config_use_prefix(config_file)
    if prefix is None:
        return None
    target = _scalar_word(_read_firebaserc(root), expected)
    return None if target is None else f"{prefix} {target}"


def _config_alias_lines(expected: dict, root: str, config_file: str) -> list[str]:
    """dict 期待値に対する `--config` 付きの切替行 (`_alias_lines` と同じ規則)。無ければ空。"""
    prefix = _config_use_prefix(config_file)
    if prefix is None:
        return []
    lines, _skipped, _unreachable = _alias_lines(expected, prefix, _read_firebaserc(root))
    return lines


def _target(value) -> str | None:
    """`firebase use` / `--project` に入れる alias / project ID。許容形でなければ None。"""
    return shell_word.arg(value, shell_word.NAME)


def _reaching_word(projects: dict[str, str] | None, name: str, project: str) -> str | None:
    """`firebase use <name>` / `--project <name>` に入れる語。project に着かなければ None。

    firebase-tools は name を `.firebaserc` の alias として先に解決する (`_resolve_alias`)。
    解決先が project でない (別の project を指す alias・alias が無く名前が project ID として
    扱われる)、`.firebaserc` を firebase-tools と同じ内容に読めると確かめられない
    (`projects` が None)、`firebase use` の許容形から外れる、のどれかなら None (案内しない)。
    """
    if projects is None or _resolve_alias(projects, name) != project:
        return None
    return _target(name)


def _alias_lines(
    expected: dict, command: str, projects: dict[str, str] | None
) -> tuple[list[str], bool, bool]:
    """dict 期待値の案内行 (`<command> <alias>  # → <project>`) と、解決先で省いた行の有無。

    command は `firebase use` (切替。各行は self-remediation で通る) か `--project`
    (flag を直す形)。`projects` は `.firebaserc` の alias → project ID (`_read_firebaserc`。
    読めると確かめられなければ None)。案内する語は firebase-tools が期待した project に
    解決するものだけ: entry ごとに alias を試し、着かなければ期待値の project ID を試し、
    どちらも着かなければ行にしない (`_reaching_word`)。alias か project が許容形から外れる
    entry も行にしない。alias はコマンドの引数なので `firebase use` の許容形
    (`shell_word.NAME`)。`#` の後ろの project はコメントで、問題になるのは改行 (コメントの外に
    出てコマンドになる) なので、一般の許容形 (`shell_word.WORD`。改行・空白・制御文字・非 ASCII
    を弾く) に限る — ドメイン付きの project ID (`example.com:my-project`) も行にできる。
    省いた entry があれば、その旨と手での確認を最後の行に添える (許容形が理由なら
    `_SKIPPED_LINE`、解決先が理由なら `_UNREACHABLE_LINE`)。案内できる行が 1 つも無ければ空。
    返す 2 つの bool は、許容形を理由に省いた entry があるか・解決先を理由に省いた entry があるか
    (行が無いときの文を選ぶ。`_no_line_by_hand`)。
    """
    lines, skipped, unreachable = [], False, False
    for alias, project in expected.items():
        if not (isinstance(project, str) and project):
            continue
        project_arg = shell_word.arg(project)
        if project_arg is None or _target(alias) is None:
            skipped = True
            continue
        word = _reaching_word(projects, alias, project) or _reaching_word(projects, project, project)
        if word is None:
            unreachable = True
            continue
        line = f"  {command} {word}  # → {project_arg}"
        if line not in lines:
            lines.append(line)
    if lines and skipped:
        lines.append(_SKIPPED_LINE)
    if lines and unreachable:
        lines.append(_UNREACHABLE_LINE)
    return lines, skipped, unreachable


# dict 期待値で、許容形を理由に案内行を 1 つも作れなかったときの文。`期待=` に示すのは project ID
# (`#` の後ろなので一般の許容形 WORD で見る。`:` を許す) なので、firebase の許容形 (NAME_RULE) は
# alias にだけ掛ける (`期待=example.com:right-project のいずれか` の `:` を理由に読ませない)。
_CHECK_BY_HAND_DICT = (
    f'alias か project ID が{shell_word.UNSAFE} (alias に{shell_word.NAME_RULE})。'
    f'accounts.local.json の "{ACCOUNT_KEY}" を手で確認してください'
)


def _no_line_by_hand(skipped: bool, unreachable: bool) -> str:
    """dict 期待値で案内できる行が 1 つも無いときの、手で確認させる文。

    許容形で省いた entry (`shell_word.UNSAFE` の理由) と解決先で省いた entry が混在するときは、
    両方の文を連結する (片方だけだと、もう一方の理由が文面から消える)。
    """
    if skipped and unreachable:
        return f"{_CHECK_BY_HAND_DICT}。{_UNREACHABLE_BY_HAND}"
    return _UNREACHABLE_BY_HAND if unreachable else _CHECK_BY_HAND_DICT


def _login_then(unreachable: bool) -> str:
    """「ログインしたうえで」の前置き。コマンドの形を案内する deny は `firebase login` と書く。

    案内できるコマンドが無い deny (解決先で省いた) は、`firebase login` の語を書かない:
    dispatcher は REMEDIATION_PATTERNS (`firebase login\\b`) に当たる文面に「案内されたコマンドは
    単独で実行」の注記を付けるので、案内していないのに付くことになる。
    """
    return "ログインしたうえで、" if unreachable else "firebase login の後、"


def _scalar_word(projects: dict[str, str] | None, project: str) -> str | None:
    """scalar 期待値 (project ID) に切り替わる `firebase use` / `--project` の語。無ければ None。

    project ID そのもの。ただし `.firebaserc` で同じ名前の alias が別の project を指している
    (影になっている) とき、`.firebaserc` を firebase-tools と同じ内容に読めると確かめられない
    ときは None。影のときに project を指す別の alias を案内しない: scalar の期待値に対する
    self-remediation (`is_self_remediation`) は期待値そのものの名前しか通さないので、alias の
    `firebase use` は検証に回って deny され、案内がまた行き止まりになる (判定は変えない)。
    """
    return _reaching_word(projects, project, project)


def _scalar_project_flag_word(projects: dict[str, str] | None, project: str) -> str | None:
    """scalar 期待値に対する `--project` の語。project ID (`_scalar_word`)、影のときは先頭の alias。

    `--project` の値は verify() が `.firebaserc` で解決して照合する (alias を渡しても通る) ので、
    project ID が影になっているとき (`_scalar_word` が None) は、期待した project を指す alias のうち
    `_reaching_word` が通る先頭 (名前順) を案内する。無ければ None。
    `firebase use` の案内には使わない (そちらは `is_self_remediation` が期待値そのものしか通さない)。
    """
    word = _scalar_word(projects, project)
    if word is not None or projects is None:
        return word
    for alias in sorted(a for a, p in projects.items() if p == project):
        word = _reaching_word(projects, alias, project)
        if word is not None:
            return word
    return None


def _project_flag_lines(
    expected: dict, projects: dict[str, str] | None
) -> tuple[list[str], bool, bool]:
    """dict 期待値に対する `--project <alias>` の候補行。

    `--project` 指定による不一致では、アクティブ project を切り替える
    `firebase use <alias>` を案内しても解決しない — そのコマンドは書かれた
    `--project` の値で実行されるので、切り替えても同じ deny を繰り返す
    (案内どおりに直しても通らない = remediation loop)。flag 自体を直す形を案内する。
    kubectl の `--context` / gcloud の `--project` 不一致文面と同じ方針。
    """
    return _alias_lines(expected, "--project", projects)


def _no_current_deny(expected, valid: list, root: str, config_file: str | None) -> str:
    """現在の project を取得できないときの deny 文面 (verify() から切り出した本体)。

    `valid` は dict 期待値の project ID (scalar では使わない)。
    """
    if shutil.which("firebase") is None:
        return (
            "Firebase: firebase コマンドが見つかりません。"
            "npm install -g firebase-tools でインストールしてください。"
        )
    head = "Firebase: 現在のプロジェクトを取得できません。"
    if config_file is not None:
        # 同じ `--config` を付けた切替を案内できればそれを出す (v0.27.0)。
        if isinstance(expected, dict):
            lines = _config_alias_lines(expected, root, config_file)
            if lines:
                return (
                    f"{head}firebase login の後、以下のいずれかで切り替えてください:\n"
                    + "\n".join(lines)
                )
        else:
            switch = _config_scalar_switch(expected, root, config_file)
            if switch is not None:
                return f"{head}firebase login && {switch} を実行してください。"
        # 案内できないときは文で案内する。期待値は示す (示せる形のものだけ。不一致の deny と
        # 同じ)。0.17.1 は同じコマンドの deny で `firebase use <期待値>` を案内し、どの project に
        # 切り替えるかを言っていた。示さないとそれが文面から消える。
        values = valid if isinstance(expected, dict) else [expected]
        either = " のいずれか" if isinstance(expected, dict) else ""
        return (
            f"{head}期待={shell_word.shown_all(values)}{either}。"
            f"ログインしたうえで、{_config_switch_guide(values)}。"
        )
    if isinstance(expected, dict):
        # `firebase use YOUR_PROJECT` のような placeholder は self-remediation に
        # 乗らず同じ deny を繰り返すため、alias ごとの具体コマンドを案内する。
        lines, skipped, unreachable = _alias_lines(expected, "firebase use", _read_firebaserc(root))
        if not lines:
            # 案内できる行が無くても期待値は示す (許容形のものだけ。`--config` 付きのコマンドの
            # 同じ deny と同じ部品)。この deny の案内は「期待した project に切り替えて」で、どの
            # project かが要る。出所は `_CHECK_BY_HAND` / `_UNREACHABLE_BY_HAND` が言うので
            # `_EXPECTED_NOT_SHOWN` は添えない。
            by_hand = _no_line_by_hand(skipped, unreachable)
            return (
                f"{head}期待={shell_word.shown_all(valid)} のいずれか。"
                f"{_login_then(unreachable)}期待した project に切り替えてください ({by_hand})。"
            )
        return (
            f"{head}firebase login の後、以下のいずれかで切り替えてください:\n"
            + "\n".join(lines)
        )
    target = _scalar_word(_read_firebaserc(root), expected)
    if target is None:
        # 期待値は示す (dict で案内できる行が無いときと同じ)。
        by_hand = _CHECK_BY_HAND if _target(expected) is None else _UNREACHABLE_BY_HAND
        return (
            f"{head}期待={shell_word.shown_all([expected])}。"
            f"{_login_then(by_hand is _UNREACHABLE_BY_HAND)}"
            f"期待した project に切り替えてください ({by_hand})。"
        )
    return f"{head}firebase login && firebase use {target} を実行してください。"


def verify(expected, project_dir: str, env=None, context=None) -> str | None:
    """context: 候補コマンドのコンテキスト option (`{"project": "<alias|id>", "config": "<path>"}`)。

    `--project` / `-P` はその実行だけ対象 project を差し替えるため、アクティブ
    project ではなく **flag の値を `.firebaserc` で解決したもの**を照合する
    (CLI 本体の解決規則と同じ: alias にあれば対応 project ID、無ければ値そのもの)。
    `.firebaserc` を firebase-tools と同じ内容に読めると確かめられなければ、行き先を
    確かめられないとして deny する (v0.18.0。fail-closed)。この deny も先頭の文に期待値を
    示す (`--config` 付きのコマンドの deny と同じく、示せる形のものだけを示し、外れる値があれば
    出所を言う文を添える)。

    `--config` / `-c` (v0.18.0) は project root (読む `.firebaserc`、configstore の切替先を
    探す起点、`firebase use` の cwd) を、指定したファイルのあるディレクトリにする
    (firebase-tools の detectProjectRoot と同じ)。ファイルが見つからなければ deny する。
    `--config` 付きのコマンドの deny は、切替をコマンドの形で案内せず、そのディレクトリで
    切り替えるよう文で案内する (`_SWITCH_IN_CONFIG_DIR`)。先頭行に示す現在値と期待値も
    示せる形のものだけにし (`shell_word.shown` / `shell_word.shown_all`)、期待値に示せない値が
    あれば出所を言う文を添える (`_config_switch_guide`)。CLI から現在値を取れない
    ときのローカル設定の解決は、configstore を root (firebase-tools の projectRoot) からだけ
    探す (`_from_configstore`。`--config` の無いコマンドも同じ)。
    """
    # 期待値の形を先に検証する (不正な設定のために CLI を叩かない)。
    valid: list = []
    if isinstance(expected, dict):
        valid = [v for v in expected.values() if isinstance(v, str) and v]
        if not valid:
            return (
                'Firebase: accounts.local.json の "firebase" オブジェクトに'
                " 有効な (文字列値の) project ID が見つかりません。"
            )
    elif not isinstance(expected, str):
        return (
            f'Firebase: accounts.local.json の "firebase" は文字列または '
            f'オブジェクトで指定してください (現在: {type(expected).__name__})。'
        )

    context = context or {}
    config = context.get("config")
    if config is None:
        root, config_file = _project_root(project_dir), None
    else:
        config_file = _config_file(project_dir, config)
        if config_file is None:
            return _CONFIG_NOT_FOUND
        root = os.path.dirname(config_file)

    override = context.get("project")
    if override is not None:
        # `.firebaserc` は 1 回だけ読み、確かめた内容でそのまま解決する (`_read_firebaserc`)。
        projects = _read_firebaserc(root)
        if projects is None:
            # 期待値は示す (示せる形のものだけ。`--config` 付きのコマンドの deny と同じ部品)。0.17.1 は
            # 同じコマンドの deny (`--project` の不一致) で期待値を示していた。「意図した project が
            # アクティブかを確かめてから外す」には、どの project かが要る。
            values = valid if isinstance(expected, dict) else [expected]
            either = " のいずれか" if isinstance(expected, dict) else ""
            tail = "" if all(shell_word.can_show(v) for v in values) else f"。{_EXPECTED_NOT_SHOWN}"
            return (
                f"{_PROJECT_FLAG_UNCONFIRMED_HEAD} (期待={shell_word.shown_all(values)}{either})。"
                f"{_PROJECT_FLAG_UNCONFIRMED}{tail}"
            )
        resolved = _resolve_alias(projects, override)
        # コマンド自身が指定した値も、示せる形のときだけ示す (core/shell_word.py の shown。値は
        # 検出コマンドの行に出る)。
        shown = f"--project {shell_word.shown(override)}"
        if resolved != override:
            # 行き先はリポジトリの `.firebaserc` の値。この deny は切替を案内しないので、値が
            # 切替コマンドの形 (`x; firebase use other` / 改行入り) だと、表示だけで dispatcher
            # の「案内したコマンドは単独で実行」の注記が付く。示せる形 (`can_show`) のときだけ出す。
            shown += f" (→ {resolved})" if shell_word.can_show(resolved) else " (→ 表示しない値)"
        if isinstance(expected, dict):
            if resolved in valid:
                return None
            head = (
                f"Firebase プロジェクト不一致: コマンド指定 {shown}, "
                f"期待={shell_word.shown_all(valid)} のいずれか\n"
            )
            lines, skipped, unreachable = _project_flag_lines(expected, projects)
            if not lines:
                by_hand = _no_line_by_hand(skipped, unreachable)
                return f"{head}--project を外してください ({by_hand})"
            return (
                f"{head}--project を外すか、以下のいずれかを指定してください:\n"
                + "\n".join(lines)
            )
        if resolved == expected:
            return None
        head = f"Firebase プロジェクト不一致: コマンド指定 {shown}, 期待={shell_word.shown(expected)}"
        # 期待値の名前は `.firebaserc` の alias として先に解決される。別の project を指す alias と
        # 同じ名前だと、`--project <期待値>` は期待した project にならない (案内が自分の deny と
        # 矛盾する)。着く語だけを案内する: 期待値そのもの、影のときは期待した project を指す alias の
        # うち着く先頭 (`_scalar_project_flag_word`。`--project` の値は上で `.firebaserc` で解決して
        # 照合するので alias でも通る)。`firebase use` の案内は期待値そのものだけ (`_scalar_word`)。
        target = _scalar_project_flag_word(projects, expected)
        if target is None:
            by_hand = _CHECK_BY_HAND if _target(expected) is None else _UNREACHABLE_BY_HAND
            return f"{head} — --project を外してください ({by_hand})"
        return f"{head} — --project を外すか --project {target} を指定してください"

    current, err = _resolve(root, env, config_file)
    if err:
        return err
    if not current:
        message = _no_current_deny(expected, valid, root, config_file)
        # 取得できなかった原因が `.firebaserc` を確かめられないことにあるなら、それを添える (文面だけ。
        # 判定は上で済んでいる)。解決を試みた結果だけを見て、もう一度同じ解決を行う (deny の経路だけ)。
        if _from_local_detail(root, env, config_file)[1]:
            message += _FIREBASERC_UNCONFIRMED_LOCAL
        return message

    if isinstance(expected, dict):
        if current in valid:
            return None
        head = (
            f"Firebase プロジェクト不一致: 現在={shell_word.shown(current)}, "
            f"期待={shell_word.shown_all(valid)} のいずれか\n"
        )
        if config_file is not None:
            lines = _config_alias_lines(expected, root, config_file)
            if lines:
                return f"{head}切り替え:\n" + "\n".join(lines)
            return f"{head}{_config_switch_guide(valid)}"
        lines, skipped, unreachable = _alias_lines(expected, "firebase use", _read_firebaserc(root))
        if not lines:
            return f"{head}{_no_line_by_hand(skipped, unreachable)}"
        return f"{head}切り替え:\n" + "\n".join(lines)

    if current != expected:
        if config_file is not None:
            head = (
                f"Firebase プロジェクト不一致: 現在={shell_word.shown(current)}, "
                f"期待={shell_word.shown_all([expected])}"
            )
            switch = _config_scalar_switch(expected, root, config_file)
            if switch is not None:
                return f"{head} — 切り替え: {switch}"
            return f"{head} — {_config_switch_guide([expected])}"
        head = (
            f"Firebase プロジェクト不一致: 現在={shell_word.shown(current)}, "
            f"期待={shell_word.shown(expected)}"
        )
        target = _scalar_word(_read_firebaserc(root), expected)
        if target is None:
            by_hand = _CHECK_BY_HAND if _target(expected) is None else _UNREACHABLE_BY_HAND
            return f"{head} — {by_hand}"
        return f"{head} — 切り替え: firebase use {target}"

    return None


_USE_RE = re.compile(rf"^{_CLI}\s+use\s+(\S+)\s*$")

# self-remediation 判定で**剥がしてよい** option の allow-list。基準は
# 「`firebase use` が書き込む先を変えないこと」— `--non-interactive` / `--debug` /
# `--json` は対話と出力の制御だけで、configstore の activeProjects (verify() が
# `firebase use` で読む先) に対する書込先を変えない。
# **`--project` / `-P` / `--config` / `-c` / `--account` / `--token` は入れない** —
# 前 2 つは照合先を差し替える context option、`--config` は firebase.json を
# 名指しして project の解決先を変え、残りは認証主体を変える。
_DECORATION_FLAGS = frozenset({"--non-interactive", "--debug", "--json"})
_DECORATION_OPTIONS_WITH_VALUE: frozenset[str] = frozenset()


def is_self_remediation(candidate: str, expected) -> bool:
    """deny reason が案内する「期待プロジェクト / alias への firebase use」なら True。

    dict 期待値は alias 名 (キー) と project ID (値) の両方を受け付ける
    (deny メッセージが `firebase use <alias>` を案内するため)。装飾 option
    (`--non-interactive` / `--debug` / `--json`) は剥がしてから照合し、
    **それ以外の option が付いていたら保守的に False** (通常検証に落とす)。
    `use --add` / `--clear` / `--unalias` もここで False になる (位置引数の意味が
    変わる = 期待値への切替とは言えない)。
    """
    normalized = cli_options.strip_allowed_options(
        candidate, _DECORATION_FLAGS, _DECORATION_OPTIONS_WITH_VALUE
    )
    if normalized is None:
        return False
    m = _USE_RE.match(normalized)
    if not m:
        return False
    target = m.group(1)
    if isinstance(expected, str):
        return target == expected
    if isinstance(expected, dict):
        for alias, project in expected.items():
            if not (isinstance(project, str) and project):
                continue
            if target in (alias, project):
                return True
    return False


def is_pin_action(candidate: str) -> bool:
    """期待値が未登録のとき、PIN_HINT が案内する固定の操作 (`firebase use <x>`) なら True。

    未登録の service には照合する期待値が無く、`firebase use <x>` はそのディレクトリの
    切替先をローカルに記録するだけ (リモートの資源を変えない)。これを止めると、固定を
    案内した deny が案内どおりの操作を止める (dispatcher のキー欠落の経路で使う)。
    option の扱いは is_self_remediation と同じ (装飾 option だけを剥がし、`--add` /
    `--clear` / `--unalias` / `--project` などは False)。
    """
    normalized = cli_options.strip_allowed_options(
        candidate, _DECORATION_FLAGS, _DECORATION_OPTIONS_WITH_VALUE
    )
    return normalized is not None and _USE_RE.match(normalized) is not None
