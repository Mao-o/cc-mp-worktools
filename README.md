# cc-mp-worktools

> **Note:** Documentation is in Japanese.

Work-related Claude Code plugins.

## Requirements

- **Python 3.11+** (PATH 上の `python3`) — hook の実行に必要
- **git**

対象 OS は macOS / Linux です。**Windows は対象外**です。hook の起動は PATH 上の `python3` を前提にしており、
Windows での起動は確かめておらず、保証もしません (Windows の公式インストーラは `python3.exe` を作らないことがあります)。
下の「Development」にある `windows-latest` の CI は Python 側の判定と入出力の回帰検出のためのもので、
Windows での hook の起動や対話動作の保証ではありません。

## Install

```bash
/plugin marketplace add Mao-o/cc-mp-worktools
/plugin install <plugin-name>@mao-worktools
```

Local development:

```bash
/plugin marketplace add /path/to/this/repo
```

### バージョンの固定 (ref pinning)

`@<ref>` は **この marketplace repo の git ref を branch か tag に固定する**指定です。
固定されるのは `marketplace.json` のカタログと、そこから相対パスで参照している各
plugin の中身 (= その ref 時点の内容) です。

```bash
# main を追う (ref を省略した場合と同じ)
/plugin marketplace add Mao-o/cc-mp-worktools@main
```

- 公式仕様が marketplace source の ref として案内しているのは **branch / tag** です
  (commit を直接 pin する `sha` は plugin source 側のフィールドで、marketplace source
  には無い)。
- branch / tag を指定した marketplace も `/plugin marketplace update` でその ref の
  **最新 commit に追従**します (tag を打ち替えない限り、tag 指定は実質固定)。
- git URL 形式で追加する場合の ref 指定は `@` ではなく `#` です
  (`.../cc-mp-worktools.git#<ref>`)。
- **リリース tag は plugin ごとに分かれています** (`<plugin-name>/v<version>` 形式。
  詳細は [リリース tag](#リリース-tag))。ある plugin の tag が指しているのは
  「その plugin がその version だった時点の **marketplace 全体**」なので、ref に
  使っても**他の plugin まで同じ時点に固定されます**。「特定の plugin だけを古い
  version で止める」用途には使えません (それは plugin ごとの install 側の話です)。
- ref を指定しない運用 (= `main` を追う) が既定です。

plugin 個々のバージョンは marketplace の ref とは別管理で、各 plugin の
`plugin.json` の `version` が更新判定のキーになります。**version が bump されない限り
`/plugin update` は何も取得しません**。

## Plugins

| Plugin | Description | Trigger | Docs |
|---|---|---|---|
| `llms-docs` | Claude/AI SDK/Firebase と、同梱 presets (Next.js / Cloudflare / Vercel / Bun ほか) の公式ドキュメントの段階的調査スキル (llms.txt progressive loader) | Skill (on-demand) + SessionStart | [README](plugins/llms-docs/README.md) |
| `sensitive-files-guardrail` | 機密ファイル (.env, 秘密鍵等) のうっかり露出を予防する多段 hook (実値 redaction + .gitignore 未登録検出) | PreToolUse (Read/Bash/Edit/Write) + Stop | [README](plugins/sensitive-files-guardrail/README.md) |
| `session-facts` | セッション開始時にリポジトリの分析結果 (スタック/スクリプト/env キー等) を Markdown で注入する hook | SessionStart + SubagentStart (Explore/Plan) | [README](plugins/session-facts/README.md) |
| `external-ai-assist` | Cursor / Codex などの外部 AI CLI を並走・クロスレビューに使う hook 集 | PreToolUse (Agent/ExitPlanMode/Bash) + PostToolUse (Agent/Bash/Write/Edit/NotebookEdit) + Stop | [README](plugins/external-ai-assist/README.md) |
| `cloud-account-guard` | Bash 実行前にクラウド CLI (gh/firebase/aws/gcloud/kubectl) のアクティブアカウントを検証する hook | PreToolUse (Bash) | [README](plugins/cloud-account-guard/README.md) |
| `file-split-advisor` | 行数 tier + 責務混在シグナルを組み合わせて分割検討メモを返す非 block hook | PostToolUse (Write/Edit) | [README](plugins/file-split-advisor/README.md) |
| `verify-plugin-release` | `gh pr create` / `gh pr ready` の前に plugin repo の完了条件 (version bump・CHANGELOG・テスト・validate・競合) を検査し、満たさなければ PR 作成を止める hook | PreToolUse (Bash) | [README](plugins/verify-plugin-release/README.md) |
| `worktree-cwd-guard` | linked worktree で動く session が、同じ repo の別の checkout (main 側や他の worktree) を git の書き込み操作や Write/Edit で書き換えるのを止める hook | PreToolUse (Bash/Write/Edit/MultiEdit/NotebookEdit) | [README](plugins/worktree-cwd-guard/README.md) |
| `codex-pr-review` | GitHub PR の Codex 自動レビューを待ち、指摘対応と `@codex review` での再レビューを回す手順とスクリプト | Skill (on-demand) | [README](plugins/codex-pr-review/README.md) |
| `humanq` | beads (bd / br) の判断待ち (`human` ラベル) を端末の全プロジェクト分 localhost の画面に出し、そこでの回答を bd / br に書き戻す | SessionStart + UserPromptSubmit | [README](plugins/humanq/README.md) |
| `cc-devtool` | marketplace / plugin を作る側の支援。ひな形生成・entry のレビュー・一括 validate・実機検証の手順・CLI の版つきの仕様リファレンスと、manifest 編集後の自動 validate | Skill (on-demand) + PostToolUse (Write/Edit) | [README](plugins/cc-devtool/README.md) |
| `autonomous-dev` | 無人で回す開発の部品。`/loop` の自律ループの設計ガイド、観点を替えて何巡も監査して直す `/goal` 駆動の改善の準備、慎重 / 大胆の開発モードで実装を流すワークフロー 3 本と実装役・レビュー役のエージェント | Skill (on-demand) + ワークフロー + エージェント + SessionStart + PreToolUse (Skill) + SubagentStop | [README](plugins/autonomous-dev/README.md) |

## Privacy & data flow

**「外部送信」は plugin 自身のコードがマシン外へデータを送るかどうか**を指します。
どの hook も出力 (`additionalContext` / deny reason など) を Claude Code の会話に
入れるため、**Claude Code 本体はそれを Anthropic の API へ送ります**。下表の「なし」は
「plugin が独自に送信しない」という意味で、「一切マシンから出ない」ではありません。

| Plugin | 外部送信 | 送信先 | 送る内容 | 無効化方法 |
|---|---|---|---|---|
| `llms-docs` | **あり** (HTTPS GET) | 同梱 presets の取得先 (`plugins/llms-docs/scripts/presets.json` の `url` / `index_url`。ホストの一覧は [llms-docs の README](plugins/llms-docs/README.md#同梱-presets))、`body: fetch` の preset (Firebase / Zed / Amp) が `llms.txt` に並べる各ページ (必要なときに 1 ページずつ) と、そのホストの `robots.txt` (`respect_robots: true`。同梱 presets では `body: fetch` の preset はすべて該当)、利用者が `sources.json` に書いた URL | リクエストヘッダのみ (User-Agent, Accept-Encoding, 条件付き `If-None-Match` / `If-Modified-Since`)。リポジトリの内容・ファイル内容は送らない | 専用の無効化変数は無い。Skill を呼ばなければ取得は走らず、キャッシュが新しい間は再取得もしない。完全に止めるなら plugin を無効化する |
| `external-ai-assist` | **あり** (第三者 AI CLI 経由) | Cursor CLI (`cursor-agent` / `cursor`) と Codex CLI (`codex`) が各社のクラウドへ送る | Explore サブエージェントの prompt、ExitPlanMode の plan 本文、そのターンに編集したパスの `git diff HEAD` | `EXTERNAL_AI_EXPLORE_PARALLEL=0` / `EXTERNAL_AI_PLAN_REVIEW=0` / `EXTERNAL_AI_POST_REVIEW=0` (既定はいずれも有効)。対象 CLI が PATH に無ければ何もしない |
| `cloud-account-guard` | **あり** (間接) | 起動するクラウド CLI 経由。`gh auth status` はトークンを API で検証するため往復が入り、`aws sts get-caller-identity` は AWS STS を呼ぶ。`gcloud` / `kubectl` / `firebase` の照合はローカル設定の読み取り | CLI に渡すのは固定引数のみ。リポジトリの内容・`accounts.local.json` の中身・Firebase configstore のトークンは送らない | `CLOUD_ACCOUNT_GUARD_MODE=off` (既定 `enforce`)。`off` は照合自体を行わず CLI も起動しない |
| `sensitive-files-guardrail` | なし | — | ローカルの読み取りと read-only な `git` 呼び出しのみ | 該当なし |
| `session-facts` | なし | — | ローカルの read-only な `git` 呼び出しのみ。env は `.env.example` 等のテンプレートから**キー名だけ**を読む (値は読まない) | 該当なし |
| `file-split-advisor` | なし | — | 外部プロセスを一切起動しない | 該当なし |
| `verify-plugin-release` | **あり** (間接) | 起動する `git fetch` (origin) / `gh pr view` (GitHub API) / `claude plugin validate` 経由 | コマンドに渡すのは base branch 名・PR 番号などの固定引数のみ。リポジトリの内容は plugin 自身は送らない (`git fetch` は取得のみ) | `VERIFY_PLUGIN_RELEASE_MODE=off` (既定 `enforce`)。fetch だけ止めるなら repo の設定で `"fetch": false` |
| `worktree-cwd-guard` | なし | — | ローカルの read-only な `git` 呼び出し (`rev-parse` / `worktree list`) のみ | 該当なし |
| `codex-pr-review` | **あり** (GitHub API) | `gh` 経由で GitHub | 状態確認は読み取りのみ。`pr-codex-trigger.sh` は引数のサマリと `@codex review` を PR にコメントとして投稿する | Skill を呼ばなければ何もしない |
| `humanq` | なし | — | 127.0.0.1 で待ち受ける画面のサーバーを常駐させ、登録したプロジェクトで `bd` か `br` (プロジェクトごとに決まる) を起動して読み書きする (書き込みは画面で回答・取り消しを押したときだけ) | plugin を無効化し、サーバーは state dir の `server.json` の pid を kill する |
| `cc-devtool` | **あり** (間接。同梱スクリプト経由) | `claude plugin validate` 経由。hook が manifest の編集のたびに自動で走らせる validate は、`DISABLE_TELEMETRY=1` と `CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=1` を付けて起動する。2026-12-01・CLI 2.1.333 (macOS) の観測では接続は 0 件。利用者が手で打つ validate と、同梱スクリプト (`validate_all.py` / `probe_cli_spec.py`) が起動する validate は利用者の環境のままで、同じ日・同じ版を既定の設定で観測したところ、3 回とも `api.anthropic.com` とログの受け口 (`http-intake.logs.us5.datadoghq.com`) へ接続した | plugin 自身は何も渡さない (validate に渡すのはローカルのディレクトリのパスだけ)。CLI が送る中身は TLS のため確かめていない。ひな形の生成は外へ接続せず、`--root` の中だけに書く | スクリプトは Skill を呼ばなければ走らない。スクリプトが起動する validate も、利用者の環境に `DISABLE_TELEMETRY=1` か `CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=1` があれば、同じ観測で接続は 0 件だった。hook を止めるなら plugin を無効化する (専用の無効化変数は無い) |
| `autonomous-dev` | なし | — | plugin のコードは送らない。Skill の指示で Claude が、対象リポジトリに手順書と状態ファイル (`.claude/improve/`) を書き、振り返りの記録を plugin のデータ置き場に書く。利用者が選んだときだけ、振り返りの改訂案を `gh` で GitHub Issues (この plugin のソース repo を含む) に起票し、監査役に Codex を選ぶと Codex CLI が対象リポジトリを読む。同梱の `loopctl.py` は、利用者が対象リポジトリへ写して起動したときだけ `git push` と `gh` (CI の起動・アカウントの確認) を使う。hook は外へ送らない: SessionStart がプロジェクトの `CLAUDE.md` / `AGENTS.md` / `CLAUDE.local.md` / `.claude/CLAUDE.md` から `開発モード:` の行を読んで結果を会話に出し、SubagentStop が実装役のサブエージェントの報告の「フィードバック」節 (作業ディレクトリのパスを含む) を plugin のデータ置き場に追記し、PreToolUse は実装役の中からの Skill 呼び出しだけを判定する。ワークフローは、渡された worktree で実装役に commit させる (push はしない) | hook は plugin を無効にすると止まる (個別の切り替えは無い)。Skill とワークフローは、呼ばなければ何もしない |

`external-ai-assist` には送信内容の除外規則 (`.env*` / `*.pem` / `*service-account*.json`
など) がありますが、**これは plugin が渡す差分の範囲を絞るだけ**です。起動された外部 AI
CLI は読み取り権限を持つエージェントなので、作業ツリー内の他のファイルを自ら読むことが
できます (read-only 起動が禁じるのは書き込みで、読み取りではありません)。外部に出せない
ファイルがあるリポジトリでは、この plugin を無効化してください。

脆弱性の報告方法と各 plugin の脅威モデルの前提は [SECURITY.md](SECURITY.md) にあります。

## Codex support

この marketplace は Claude Code 向けが主体です。Codex (`codex-cli`) 向けにも配線されて
いるのは現状 `session-facts` のみで、Codex の hooks framework が Claude Code の
`SessionStart` とほぼ同型であることを利用しています (詳細:
[plugins/session-facts/CHANGELOG.md](plugins/session-facts/CHANGELOG.md) の
「Codex plugin 兼用対応」節)。他 plugin は hook 専用または Skill 主体で、Codex 側の
配線・動作検証を未実施のため対象外です。

| Plugin | Codex 対応 | 非対応の理由 / 備考 |
|---|---|---|
| `llms-docs` | 非対応 | Skill が主体 (SessionStart hook は補助)。Codex 向けの配線・検証は未実施 |
| `sensitive-files-guardrail` | 非対応 | PreToolUse/Stop hook 専用。Codex 側の対応可否は未検証 |
| `session-facts` | **対応** (`.codex-plugin/`) | コアが必要とするのは SessionStart のみで Codex の hooks framework と互換。`SubagentStart`相当は matcher 未確認のため保留 |
| `external-ai-assist` | 非対応 | PreToolUse/PostToolUse/Stop hook 専用。Claude 固有のツール名 (Agent/ExitPlanMode/NotebookEdit) に依存するため移植は未着手 |
| `cloud-account-guard` | 非対応 | PreToolUse hook が主機能 (同梱 Skill 3 本は補助)。Codex 側の対応可否は未検証 |
| `file-split-advisor` | 非対応 | PostToolUse hook 専用。Codex 側の対応可否は未検証 |
| `verify-plugin-release` | 非対応 | PreToolUse (Bash) hook 専用。Codex 側の対応可否は未検証 |
| `worktree-cwd-guard` | 非対応 | PreToolUse hook 専用。Codex 側の対応可否は未検証 |
| `codex-pr-review` | 非対応 | Skill 主体。Codex 向けの配線・検証は未実施 |
| `humanq` | 非対応 | SessionStart / UserPromptSubmit hook が主体。Codex 側の対応可否は未検証 |
| `cc-devtool` | 非対応 | Claude Code の plugin / marketplace の開発支援 (`claude plugin validate` 前提) |
| `autonomous-dev` | 非対応 | Skill・ワークフロー・エージェントが主体。`/loop`・`/goal`・Workflow ツールなど Claude Code の機能を前提にしている |

### Install for Codex (session-facts)

```bash
codex plugin marketplace add Mao-o/cc-mp-worktools
```

続けて `codex plugin add` で `session-facts` を有効化してください。**上記を含め、
Codex 側のコマンド引数はこの repo では未検証です。**正確な構文は Codex CLI の
バージョンで変わりうるため `codex plugin --help` で確認してください。

裏が取れているのは「`codex-cli 0.142.2` で `session-facts` が `installed, enabled`
になり、manifest / hook が error なく受理された」ところまでです
(詳細は [plugins/session-facts/CHANGELOG.md](plugins/session-facts/CHANGELOG.md))。

## Renamed / removed plugins

過去に名前が変わった、または削除された plugin です。旧名のまま install 済みの場合は
`/plugin update` では追従できず古いバージョンのまま残るため、手動で入れ替えてください。

| 旧名 | 現在 | 対応 |
|---|---|---|
| `doc-researcher` | `llms-docs` (0.9.0 で rename) | `/plugin uninstall doc-researcher@mao-worktools` → `/plugin install llms-docs@mao-worktools` |
| `sensitive-files-guard` | `sensitive-files-guardrail` (0.14.x で rename) | `/plugin uninstall sensitive-files-guard@mao-worktools` → `/plugin install sensitive-files-guardrail@mao-worktools` |
| `verify-cloud-account` | `cloud-account-guard` (0.23.0 で rename) | `/plugin uninstall verify-cloud-account@mao-worktools` → `/plugin install cloud-account-guard@mao-worktools`。設定ファイルと環境変数の移し方は下記 |
| `agent-org` | 別 marketplace へ分離 (本 marketplace では削除) | `/plugin uninstall agent-org@mao-worktools` (後継 plugin は本 marketplace の対象外) |

`sensitive-files-guard` → `sensitive-files-guardrail` の rename に伴い、
`patterns.local.txt` の設置先も `~/.claude/sensitive-files-guard/` から
`~/.claude/sensitive-files-guardrail/` に変わっています。旧パスは互換のため
fallback 読み込みされ移行警告が出ますが (新旧どちらも存在する場合は新パスのみを
採用し旧パスは無視される)、次のコマンドで新パスに移してください:

```bash
mkdir -p ~/.claude/sensitive-files-guardrail
mv -n ~/.claude/sensitive-files-guard/patterns.local.txt ~/.claude/sensitive-files-guardrail/patterns.local.txt
```

新パスに既にファイルがある場合、`-n` により上書きせず何もしません。
新パス側が権威なので、旧パスにしか無い行が必要なときだけ手で追記してください。

`verify-cloud-account` → `cloud-account-guard` の rename では、設定の置き場所と
環境変数の名前も変わりました。**旧パス・旧変数名は読まれません** (互換の読み込みは
ありません)。移さないと、そのプロジェクトでは期待値ファイルが見つからない扱いになり、
親ディレクトリやグローバル既定の期待値で照合されます。

| 旧 | 新 |
|---|---|
| `<project>/.claude/verify-cloud-account/accounts.local.json` | `<project>/.claude/cloud-account-guard/accounts.local.json` |
| `~/.claude/verify-cloud-account/accounts.local.json` (グローバル既定) | `~/.claude/cloud-account-guard/accounts.local.json` |
| `VERIFY_CLOUD_ACCOUNT_MODE` / `_AUTO_SWITCH` / `_DEBUG` | `CLOUD_ACCOUNT_GUARD_MODE` / `_AUTO_SWITCH` / `_DEBUG` |
| `/verify-cloud-account:*` (skill) | `/cloud-account-guard:*` |

プロジェクトごとに次を実行し、`.gitignore` に旧パスを書いていた場合は新パスの行も
足してください:

```bash
mkdir -p .claude/cloud-account-guard
mv -n .claude/verify-cloud-account/accounts.local.json .claude/cloud-account-guard/accounts.local.json
```

plugin README にパス設定の詳細があります
([plugins/sensitive-files-guardrail/README.md](plugins/sensitive-files-guardrail/README.md))。

過去の rename は旧 entry を残さない clean-cut 方針でしたが、今後の rename は
1 リリース旧 entry を残し deprecation 通知を出す方針に変更しています
([CLAUDE.md](CLAUDE.md) 参照)。

## Development

```bash
# Load a single plugin for testing (no marketplace registration needed)
claude --plugin-dir ./plugins/<plugin-name>

# Validate the marketplace manifest, every plugin manifest, and repo consistency
make validate

# Lint (ruff; config lives in pyproject.toml)
make lint

# Run every plugin's unit tests
make test
```

時間を測るテスト (入力を大きくして処理が線形か・制限時間内に終わるかを確かめるもの) は、
CPU を多く使うため、切り替え `RUN_TIMING_TESTS` に対応した plugin では、既定の suite で飛ばし、
`RUN_TIMING_TESTS=1` を立てたときだけ走らせます。
`make test` (`scripts/test-all.sh`) と CI は立てて走らせます (外から `RUN_TIMING_TESTS=0` を渡したときだけ飛ばし、
ほかの値は 1 に揃えます)。

CI (`.github/workflows/validate.yml`) は `make validate` 相当のチェックに加え、
`ruff check` と、**Python 3.11 / 3.12 / 3.13 の matrix** でのユニットテストを回します。
加えて、sensitive-files-guardrail の 2 suite と verify-plugin-release / worktree-cwd-guard を
`windows-latest` で回す `tests-windows` job が **PR / main push のゲート**に入っています
(リリース tag の付与もこの job の green を待ちます)。cloud-account-guard は、Windows の
設定 dir の決め方を確かめる 1 モジュール (`tests.test_windows_config_dir`) だけをこの job で回します
(suite 全体は FIFO などを使うため Windows には未対応です)。それ以外の plugin の Windows 対応は
未検証です。この job は Python 側の判定と入出力の回帰を検出するためのもので、Windows での hook の起動や
対話動作は確かめていません (Windows は対象外です。[Requirements](#requirements) を参照)。hook の起動には、どの plugin も PATH 上の `python3` が必要です。

開発フロー・テスト規約・version と CHANGELOG の運用は
[CONTRIBUTING.md](CONTRIBUTING.md)、この repo 固有の設計上の注意点は
[CLAUDE.md](CLAUDE.md) にあります。

## リリース tag

リリース tag は **plugin ごと**に打ち、名前は `<plugin-name>/v<version>` です
(`plugin.json` の `version` と 1:1)。

```
sensitive-files-guardrail/v0.33.1
session-facts/v0.12.0
```

- **push 時点の版の tag は手で打ちません。** main への push で CI が、各 plugin の `plugin.json` の
  version に対応する tag が無ければ annotated tag を作って push します
  (validate / lint / tests が green のときだけ)。
- 例外は、1 回の push に同じ plugin の bump が複数入ったときの途中の版です。CI が打つのは
  push 時点の版だけなので、途中の版の tag は maintainer が push のときに、その版が main に
  入った commit へ同じ書式の annotated tag で打ちます (版と tag を 1:1 に保つため)。
  その commit は CI を個別には通っていません。
- 既存 tag は打ち替えません。
- **旧規約の `v0.2.0` 〜 `v0.14.0` はそのまま残していますが、今後は打ちません。**
  marketplace 全体を指すもの (`v0.2.0`) と個別 plugin のリリースを指すもの
  (`v0.3.2` / `v0.11.0` / `v0.12.0` / `v0.14.0`) が名前から区別できず混在して
  いたため、plugin 別の形式に切り替えました。
- plugin の更新判定に使われるのは tag ではなく `plugin.json` の `version` です
  (tag は「その版がどの commit に入っているか」を後から辿るための印)。

## Changelog

変更履歴は**粒度で置き場所が分かれています**。

| 変更の種類 | 置き場所 |
|---|---|
| plugin の機能追加・修正 | `plugins/<name>/CHANGELOG.md` |
| plugin entry の追加 / rename / 削除、root ドキュメント、CI、共通スクリプト、repo 衛生 | root の [CHANGELOG.md](CHANGELOG.md) |

root の `CHANGELOG.md` は **marketplace 全体の変更だけ**を日付見出しで記録します。
marketplace 自体はバージョン番号を持たず (更新判定のキーは各 plugin の `plugin.json`
の `version`)、plugin のバージョンと混同されないようにするためです。

## License

MIT
