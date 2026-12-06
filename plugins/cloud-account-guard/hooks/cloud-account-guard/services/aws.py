"""AWS アカウント検証。"""
from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path

from core import budget, cli_config, shell_word

# `\b` はハイフンも語境界扱いするため `aws-vault exec prod -- aws s3 rm` のような
# **別コマンド**まで aws として拾ってしまう (aws-vault は hook の既定 profile で
# sts を実行するので、未設定なら永久 deny、既定が期待値なら実行 profile が別でも
# allow という二重の誤り)。空白または終端が続く形だけに限定する。
PATTERNS = [r"^aws(?=\s|$)"]
# option を審査する READONLY エントリは名前付き定数にする (READONLY_SAFE_OPTIONS が
# 同じ文字列をキーに参照するため。literal を 2 箇所に書くと、片方を直したときに
# 宣言が黙って無効化される)。
_RO_CONFIGURE = r"^aws\s+configure(?!\s+export-credentials\b)\b"
READONLY = [
    r"^aws\s+sts\s+get-caller-identity\b",
    # 認証取得系 (`aws sso login|logout` / `aws login|logout` / `aws configure ...`) は
    # クラウド資源を変更せず、ローカルの認証状態・profile 設定を作るだけ
    # (`sso login` は SSO token の取得、`aws login` はブラウザ sign-in、`configure` は
    # ~/.aws 配下の編集のみ。gh の SSH 鍵アップロードのようなリモート write は無い)。
    # 未ログインだと sts が失敗して deny され、deny 文面が案内する `aws sso login`
    # 自体が deny される remediation loop になるため素通しする。直後の write は
    # (STATE_CHANGING で成功 cache も破棄されるため) 次回 hook で再検証される。
    # `aws configure export-credentials` (認証情報を stdout に出す) だけは
    # `gh auth token` / `gcloud auth print-access-token` と同じく検証対象のまま。
    #
    # **認証取得系と `configure` を別エントリに分けてある** (挙動は分ける前と同じ)。
    # `configure` 側だけ READONLY_SAFE_OPTIONS で option を審査したいため。認証取得系は
    # 未ログインのデッドロックを解くためのエントリなので審査しない — 審査すると
    # `aws sso login --profile p` (deny 文面が案内する形) が QUERY に降格して
    # 検証予算を使い始める。
    r"^aws\s+(sso\s+(login|logout)|login|logout)\b",
    _RO_CONFIGURE,
    # 情報系 (バージョン / ヘルプ表示) はアカウント検証不要。診断で打つ
    # `command aws --version` 等が誤って検証対象になり deny されるのを防ぐ。
    r"^aws\s+(--version|--help|version|help)\b",
]
# `aws configure ...` で「これが付いていても readonly」と言える option。
# 実質 global option (`--profile` / `--region` / `--output` 等) だけで、
# それ以外が付いていたら READONLY を取り消して QUERY に降格する。
READONLY_SAFE_OPTIONS = {_RO_CONFIGURE: frozenset()}
# 認証情報を出力する形。READONLY / QUERY を取り消して WRITE 扱いにする。
# - `configure export-credentials`: 無条件 (READONLY の lookahead と二重に塞ぐ)
# - `configure get`: **operand が secret のときだけ**。`aws configure get region` は
#   状態確認なので READONLY のまま残す。option の位置に依らず拾えるよう、
#   `get` 以降のどこかに secret の変数名が現れる形で書く
#   (`aws_access_key_id` は識別子なので**含めない** — 表を推測で広げない)
# - `sts get-session-token`: 一時認証情報を stdout に出す (QUERY の
#   `get-\S+` にも当たるので、DISCLOSING を先に見る順序がここで効く)
DISCLOSING = [
    (r"^aws\s+configure\s+export-credentials(?=\s|$)", frozenset()),
    (
        r"^aws\s+configure\s+get\b.*\b(aws_secret_access_key|aws_session_token)\b",
        frozenset(),
    ),
    (r"^aws\s+sts\s+get-session-token(?=\s|$)", frozenset()),
    # リモートの secret / 復号値そのものを出力する read (0.14.0)。`get-*` 形は
    # 一括で QUERY だが、これらは期待外アカウントの secret を context に出す点で
    # `gh auth status --show-token` と同クラスなので DISCLOSING に置く。
    # QUERY の get-* より先に見るので不一致は deny になる。
    (r"^aws\s+secretsmanager\s+(get-secret-value|batch-get-secret-value)(?=\s|$)", frozenset()),
    (r"^aws\s+ssm\s+get-parameters?(-by-path)?\b.*\s--with-decryption(?=\s|$)", frozenset()),
    (r"^aws\s+kms\s+decrypt(?=\s|$)", frozenset()),
    # `sts get-session-token` と同じ**一時 credential 発行 API**。`get-*` 形は
    # 一括で QUERY なので、兄弟 API を塞がないと片方だけ検証される非対称になる。
    (r"^aws\s+sts\s+get-federation-token(?=\s|$)", frozenset()),
    # 出力そのものが認証トークンの read。docker login 用パスワード /
    # kubeconfig 用 bearer token / パッケージレジストリ用トークンを stdout に出す
    # ので、`gh auth token` と同クラス (名前が `get-*` なので QUERY に落ちていた)。
    (
        r"^aws\s+(ecr(-public)?\s+get-login-password|eks\s+get-token"
        r"|codeartifact\s+get-authorization-token)(?=\s|$)",
        frozenset(),
    ),
]
# リモート read (資源を変更しない)。不一致でも deny せず警告のみで通す。
QUERY = [
    r"^aws\s+\S+\s+(describe|list|get)-\S+",
    r"^aws\s+s3\s+ls(?=\s|$)",
    r"^aws\s+s3api\s+(list|get|head)-\S+",
]
# アカウント状態 (次の aws がどの認証情報で動くか) を変えうるコマンド。
# dispatcher が検出すると aws の成功 cache を破棄する。表示系の
# `aws configure list|list-profiles|get|export-credentials` は状態を変えないので除外
# (deny 文面が案内する list-profiles のたびに sts を打ち直さないように)。
STATE_CHANGING = [
    r"^aws\s+(sso\s+(login|logout)|login|logout"
    r"|configure(?!\s+(list|list-profiles|get|export-credentials)\b))\b",
]
# CLI 名直後に置ける global option (`aws --profile prod sso login`)。dispatcher が
# 剥がした形 (`aws sso login`) でも READONLY / STATE_CHANGING を判定する
# (core/cli_options.py)。
GLOBAL_OPTIONS_WITH_VALUE = frozenset({
    "--profile", "--region", "--output", "--query", "--endpoint-url", "--color",
    "--ca-bundle", "--cli-read-timeout", "--cli-connect-timeout", "--cli-binary-format",
})
GLOBAL_FLAGS = frozenset({
    "--debug", "--no-verify-ssl", "--no-paginate", "--no-sign-request", "--no-cli-pager",
    "--cli-auto-prompt", "--no-cli-auto-prompt",
})
# 「どの認証情報で実行するか」をコマンド側で指定する option (v0.9.0)。dispatcher が
# 候補全体から値を拾い (core/cli_options.find_context_options)、verify に渡す。
# `aws --profile other s3 rm ...` を hook の既定 profile で検証すると
# 「検証は既定 / 実行は other」の false-allow になるため、検証もその profile で行う。
CONTEXT_OPTIONS = {"--profile": "profile"}
# CLI がどのアカウントで動くかを決める env (成功 cache のキーに含める。
# services/__init__.py の IDENTITY_ENV_* 契約)。profile・認証情報・config の場所は
# すべて `AWS_` で始まるので prefix で拾う (`AWS_REGION` 等も入るが、再検証が
# 増えるだけで安全側)。
IDENTITY_ENV_VARS = frozenset({"HOME"})
IDENTITY_ENV_PREFIXES = ("AWS_",)
ACCOUNT_KEY = "aws"

# deny 文面で案内する remediation コマンド (引数付きの実コマンド形) の正規表現。
# dispatcher は verify() の返り値にこれが一致するときだけ「単独で実行せよ」の注記を
# 付ける。コマンド名だけの言及 (「firebase use がタイムアウトしました」等の診断文) や
# インストール案内・設定ファイルの型不正には一致させない。
REMEDIATION_PATTERNS = (r"AWS_PROFILE=\S", r"aws sso login\b", r"aws configure\b")
# AWS の remediation は他 service と形が違う: `AWS_PROFILE=<p>` は元のコマンドの行頭に
# 付けて初めて意味を持つインライン env で、単独で実行するものではない。汎用の
# 「案内された形のまま単独で実行」注記は誤誘導になるため、AWS 専用の文面を宣言する
# (dispatcher は REMEDIATION_NOTE があればそれを使う)。宣言した service は
# `shell_word.UNSAFE` を含む deny にも注記が付く (services/__init__.py の契約)。aws は
# 許容形から外れた profile 名を文に置き換えたうえで `AWS_PROFILE=<profile>` を必ず案内する
# (_switch_guidance) ので、それで正しい。
# 文面に個別コマンド名 (aws configure 等) を書かない: 案内本文が状況に応じて出し分ける
# (不一致時は configure を案内しない) ため、注記側で固定すると案内と食い違う。
REMEDIATION_NOTE = (
    "※ AWS_PROFILE=<profile> は元のコマンドの行頭に付けて実行してください (単独では"
    "意味がありません)。上で案内したその他のコマンドは単独で実行し、完了してから"
    "元のコマンドを実行してください (元のコマンドと同じコマンド行に連結すると、そちらが"
    "切替前の状態で検証されて再び deny されます)。"
)
SETUP_HINT = (
    'AWS 最小例: {"aws": "123456789012"}。'
    "aws sts get-caller-identity --query Account で現在値を確認可"
)
# builder (scripts/accounts_builder.py) の書込前スキーマ検証が参照する契約。
# aws の期待値は Account ID の文字列のみ (verify() も isinstance str のみ受理)。
# dict を受け付けないので DICT_ALLOWED_KEYS / DICT_VALUE_CHECK /
# SCALAR_EQUIVALENT_DICT_KEY はいずれも宣言しない (builder は dict 自体を弾く)。
ACCEPTS_DICT = False

# プロジェクトごとの固定 (v0.19.0)。`AWS_PROFILE` を settings の `env` やディレクトリ
# 単位の env ツールで設定すれば、そのディレクトリでは最初からその profile で動く。
# 期待値が未登録でも profile がこの形で固定されていれば dispatcher は止めない。
# 認証情報そのものを env に置く形 (`AWS_ACCESS_KEY_ID`) は固定とみなさない
# (どのアカウントの鍵かが名前から読めず、置き忘れた鍵でも通ってしまう)。
PIN_HINT = (
    "AWS: profile をディレクトリごとに固定するには、環境変数 AWS_PROFILE を "
    '.claude/settings.local.json の "env" か、ディレクトリ単位で環境変数を切り替える'
    "ツールで設定してください (/cloud-account-guard:project-accounts)。"
    "固定済みでも、コマンドの --profile が固定と違う値を指すと固定とみなされません。"
    "その option を外すか、固定と同じ値にしてください。"
    "コマンドの前に書いた代入 (AWS_PROFILE=<値> / AWS_REGION=<値> / AWS_PAGER= など、AWS_ で始まる環境変数と HOME) が"
    "起動時と違う値のときと、同じコマンドの前段でそれらを export / unset / 代入しているときも固定とみなされません。"
    "その代入と前段の export / unset / 代入は外し、region などは option (--region など) で指定してください "
    "(起動時と同じ値の代入は固定のままです)。"
    "sudo の後ろでは、sudo が既定で環境変数を消すので、sudo -E か sudo --preserve-env=AWS_PROFILE を"
    "付けるか、sudo の引数で AWS_PROFILE=<固定の値> を渡さないと固定とみなされません。"
)


# 固定の判定に、候補コマンドの context option (`--profile`) を使う (v0.36.6。firebase と同じ契約。
# dispatcher が `context=` を渡す)。
PIN_USES_CONTEXT = True


def is_pinned(env, project_dir: str, context=None) -> bool:
    """profile が環境変数で固定されているか (期待値が未登録のときの判定)。

    context の `--profile` が固定の値と違う profile を指すコマンドは固定されていない (v0.36.6)。
    aws は `--profile` を `AWS_PROFILE` より優先するので、そのコマンドは固定の profile では動かない。
    0.36.5 までは context を見ず、`aws --profile prod s3 rm ...` を `AWS_PROFILE=dev` の固定で通した。
    固定の値と同じ profile を指す `--profile` は固定のまま。値を静的に読めない `--profile` (`$P` など)
    は context に入らない (`cli_options.find_context_options`) ので、固定のまま (違うと確定しない)。
    """
    e = os.environ if env is None else env
    pinned = e.get("AWS_PROFILE", "")
    if not pinned.strip():
        return False
    profile = (context or {}).get("profile")
    return profile is None or profile == pinned


_ROLE_ARN_ACCOUNT_RE = re.compile(r"^arn:aws[\w-]*:iam::(\d{12}):")


def _run_sts_get_caller_identity(env=None, profile=None) -> tuple[str | None, str | None, str]:
    """aws sts get-caller-identity を実行し (account_id, cli_error, stderr_hint) を返す。

    - 取得成功: (account_id, None, "")
    - CLI 不在 / 実行不可 / timeout: (None, <deny 理由>, "")
    - 認証情報なし (stdout 空): (None, None, <stderr 先頭行または "">)
      切替案内は期待値を知っている verify() 側で組み立てる。

    env: コマンド行頭のインライン環境変数をマージした完全 env (`AWS_PROFILE` 等)。
    None なら hook プロセスの環境を継承する (builder からの呼び出し等)。
    profile: 検証対象コマンドが `--profile X` で指定していた profile 名。
    同じ option を検証コマンドにも付けることで、CLI の資格情報解決順
    (コマンドライン option > 環境変数) を実行時とそのまま揃える
    (`AWS_PROFILE` を env にマージする方式だと、行頭インライン env と
    `--profile` が食い違ったとき実行時と逆の優先順になる)。
    """
    argv = ["aws", "sts", "get-caller-identity", "--query", "Account", "--output", "text"]
    if profile:
        argv += ["--profile", profile]
    try:
        result = subprocess.run(
            argv,
            capture_output=True,
            text=True,
            timeout=budget.call_timeout(15),
            env=env,
        )
    except FileNotFoundError:
        return None, "AWS: aws コマンドが見つかりません。", ""
    except OSError as e:
        # 実行権限なし / 形式不正等。例外を漏らすと hook が異常終了して無音 fail-open になる。
        return None, f"AWS: aws コマンドを実行できません ({e})。", ""
    except subprocess.TimeoutExpired:
        return None, "AWS: aws sts get-caller-identity がタイムアウトしました。再試行するか、ネットワーク接続を確認してください。", ""
    current = result.stdout.strip()
    if not current:
        stderr_hint = result.stderr.strip().splitlines()[0] if result.stderr.strip() else ""
        return None, None, stderr_hint
    return current, None, ""


_VAR_REF = re.compile(r"\$(\w+|\{[^}]*\})", re.ASCII)


def _expandvars(value: str, src) -> str:
    """`os.path.expandvars` (POSIX) と同じ展開を、`os.environ` ではなく渡された環境 `src` で行う。

    `$NAME` / `${NAME}` を src の値に置き換え、src に無い名前はそのまま残す。
    """

    def repl(m):
        name = m.group(1)
        if name.startswith("{"):
            name = name[1:-1]
        found = src.get(name)
        return m.group(0) if found is None else found

    return _VAR_REF.sub(repl, value)


def _aws_config_path(env=None) -> Path | None:
    """AWS CLI の共有 config ファイル (`$AWS_CONFIG_FILE` または `~/.aws/config`)。

    env (行頭インライン env をマージした CLI 用 env) が渡されたときはその env だけを
    見て CLI と同じ解釈にする。HOME も AWS_CONFIG_FILE も無ければ None。
    """
    src = os.environ if env is None else env
    home = src.get("HOME")
    if not home and env is None:
        try:
            home = str(Path.home())
        except RuntimeError:
            # HOME 未設定 + pwd 不能。例外を漏らすと hook が異常終了して無音 fail-open になる。
            home = None
    explicit = src.get("AWS_CONFIG_FILE")
    if explicit:
        # botocore (configloader.raw_config_parse) は `~` の前に `$VAR` / `${VAR}` を展開する
        explicit = _expandvars(explicit, src)
        # CLI と同じく `~` を展開する。展開元の HOME は渡された env 側を使う
        # (`~user/...` は pwd で解決するため env 非依存)。
        if explicit == "~" or explicit.startswith("~/"):
            if not home:
                return None
            explicit = home + explicit[1:]
        elif explicit.startswith("~"):
            explicit = os.path.expanduser(explicit)
        return Path(explicit)
    if not home:
        return None
    return Path(home) / ".aws" / "config"


def profiles_for_account(account_id: str, env=None) -> list[str]:
    """AWS config から、期待 Account ID に対応する profile 名を出現順で返す。

    `sso_account_id = <id>` (IAM Identity Center) と
    `role_arn = arn:aws:iam::<id>:role/...` (assume-role) の 2 形式を見る。
    `[default]` は "default" として返す。ファイルが無い / 読めない / 該当なしは
    空 list。profile 名以外の内容 (sso_start_url 等) は返さず、メッセージにも出さない。

    通常のファイルでないもの (FIFO・デバイスなど) は開いても読まずに空 list
    (`cli_config.read_regular_bytes`)。0.36.2 までは普通に開いていたので、書き手のいない FIFO
    (`AWS_CONFIG_FILE=<FIFO> aws ...`) だと、CLI が答えなかったときの deny の案内を作る途中で
    読みが止まり、hook timeout で検証が飛んでいた (v0.36.3)。大きさの上限は置かない (0.36.2 と同じ)。
    """
    if not account_id:
        return []
    path = _aws_config_path(env)
    if path is None:
        return []
    try:
        text = cli_config.read_regular_bytes(path).decode("utf-8")
    except (OSError, ValueError):
        return []
    found: list[str] = []
    section: str | None = None
    for raw in text.splitlines():
        stripped = raw.strip()
        if not stripped or stripped[0] in "#;":
            continue
        if raw[0] in " \t":
            # インデントされた行はネストした sub-key (`s3 =` 配下など) で、
            # profile 直下の key ではない。
            continue
        if stripped.startswith("[") and stripped.endswith("]"):
            name = stripped[1:-1].strip()
            if name == "default":
                section = "default"
            elif name.startswith("profile "):
                section = name[len("profile "):].strip() or None
            else:
                section = None  # [sso-session x] / [services x] 等は profile ではない
            continue
        if section is None or "=" not in stripped:
            continue
        key, _, value = stripped.partition("=")
        key = key.strip().lower()
        value = value.strip()
        matched = False
        if key == "sso_account_id":
            matched = value == account_id
        elif key == "role_arn":
            m = _ROLE_ARN_ACCOUNT_RE.match(value)
            matched = bool(m) and m.group(1) == account_id
        if matched and section not in found:
            found.append(section)
    return found


def _switch_guidance(expected: str, env=None, *, include_configure: bool) -> str:
    """deny 文面の切替案内。案内するコマンドは全て hook の allow 経路にある。

    1. `AWS_PROFILE=<profile> aws ...` — 行頭インライン env。Claude Code の Bash は
       呼出ごとに env を持ち越さず、hook は Claude 本体の env を継承するため、
       `export AWS_PROFILE=...` は次の呼出にも検証にも効かない。検証に反映される
       のはこの形だけ (dispatcher が検証 subprocess に伝播する)。
    2. `aws sso login --profile <profile>` — READONLY (検証なしで実行可)。
    3. `aws configure` (認証情報なしのときのみ) — READONLY。
    `<profile>` は AWS config に期待 Account ID を持つ profile があれば具体名にする。
    profile 名はコマンドに入れる値なので、許容形 (core/shell_word.py) から外れる名前は
    コマンドにも一覧にも出さない (一覧の名前も `<profile>` に当てはめて使われる)。
    """
    profiles = profiles_for_account(expected, env)
    usable = [p for p in profiles if shell_word.arg(p) is not None]
    profile = shell_word.arg(usable[0]) if usable else "<profile>"
    lines = [
        "切り替え手順 (環境に応じて選択):",
        f"  AWS_PROFILE={profile} aws ...  # 行頭インライン指定 (Claude Code ではこの形のみ検証に反映)",
        f"  aws sso login --profile {profile}  # SSO 再ログイン (検証なしで実行可)",
    ]
    if include_configure:
        lines.append("  aws configure  # 認証情報の再設定 (検証なしで実行可)")
    if usable:
        lines.append(
            "(AWS config で期待 Account ID に対応する profile: "
            + ", ".join(usable)
            + ")"
        )
        if len(usable) < len(profiles):
            lines.append(
                f"(ほかの profile は、名前が{shell_word.UNSAFE}。AWS config を手で確認してください)"
            )
    elif profiles:
        lines.append(
            "(AWS config に期待 Account ID に対応する profile はありますが、名前が"
            f"{shell_word.UNSAFE}。AWS config を手で確認してください)"
        )
    else:
        lines.append(
            "(AWS config に期待 Account ID の sso_account_id / role_arn を持つ profile は"
            "見つかりません。profile 名は aws configure list-profiles で確認)"
        )
    lines.append(
        "export AWS_PROFILE=... は Claude Code の Bash では次の呼出に持ち越されず"
        "検証にも反映されません (ターミナル側で設定して claude を起動し直す場合のみ有効)。"
    )
    return "\n".join(lines)


def get_active_account(project_dir: str) -> str | None:
    """現在アクティブな AWS Account ID を返す。取得不可なら None。"""
    current, _err, _hint = _run_sts_get_caller_identity()
    return current


def suggest_accounts_entry(project_dir: str) -> str | None:
    """accounts.local.json の "aws" キーに書く値を提案する (Account ID 文字列)。"""
    return get_active_account(project_dir)


def verify(expected, project_dir: str, env=None, context=None) -> str | None:
    """context: 候補コマンドが指定していたコンテキスト option (`{"profile": "..."}`)。

    profile 指定があればその profile で `sts get-caller-identity` を実行し、
    「実行されるアカウント」を検証する (指定が無ければ従来どおり既定で照合)。
    """
    if not isinstance(expected, str):
        return (
            f'AWS: accounts.local.json の "aws" は文字列で指定してください '
            f'(現在: {type(expected).__name__})。'
        )

    profile = (context or {}).get("profile")
    current, err, hint = _run_sts_get_caller_identity(env, profile)
    if err:
        return err

    # どの profile で検証したかを文面に出す (既定と `--profile` 指定を区別できるように)。
    # コマンド自身が指定した値も、示せる形のときだけ示す (core/shell_word.py の shown。値は
    # 検出コマンドの行に出る)。
    scope = f" (--profile {shell_word.shown(profile)})" if profile else ""

    if current is None:
        # CLI の stderr の転記。端末の制御シーケンスや BEL を文面に残さない (v0.21.0)。
        detail = f" ({shell_word.escape_controls(hint)})" if hint else ""
        return (
            f"AWS: 認証情報を取得できません{scope}{detail}。\n"
            + _switch_guidance(expected, env, include_configure=True)
        )

    if current != expected:
        return (
            f"AWS アカウント不一致{scope}: 現在={shell_word.shown(current)}, "
            f"期待={shell_word.shown(expected)}\n"
            + _switch_guidance(expected, env, include_configure=False)
        )

    return None
